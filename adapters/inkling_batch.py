"""CounterBench v2 — reference adapter: Inkling batch audio-native.

  python3 adapters/inkling_batch.py --tasks all --trials 1 --out traces/

The model-agnostic boundary, implemented once end-to-end:
audio + menu + initial_state in  ->  tool calls out  ->  cart.py executes
them in order  ->  trace.jsonl. Nothing else in the repo knows this
system exists.

Inkling is a BATCH system: it hears the whole clip at once and emits all
tool calls in one response. Batch semantics in the trace:
  audio_cursor_ms = full audio duration for every event
  t_emit_ms       = wall clock when the response arrived
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cart import Cart, ToolError, bounded_calls  # noqa: E402
from schemas import (OutcomeType, RawCall, Trace, TraceEvent, TraceHeader,  # noqa: E402
                     dump_trace, load_menu, load_task)

PROMPT = """You are the order-ticket system at a food counter. You will hear one
uninterrupted customer audio clip. The venue menu is below as JSON.

Your ONLY job: emit tool calls that build/edit the on-screen cart.

TOOLS (emit as a JSON array, in order):
  {"name": "add_item", "args": {"sku_id": "<menu id>", "qty": <int>, "mods": ["<modifier id>"]}}
  {"name": "update_item", "args": {"line_index": <int>, "qty": <int|null>, "add_mods": [], "remove_mods": []}}
  {"name": "remove_item", "args": {"line_index": <int>}}
  {"name": "request_clarification", "args": {"missing_slot": "<slot or item>", "target_phrase": "<what you'd ask>"}}
  {"name": "flag_unavailable", "args": {"raw_phrase": "<what they asked for>"}}

RULES:
- Use exact menu sku ids and modifier ids from menu.json. Aliases are how
  customers SPEAK; ids are what you emit.
- mods are NON-DEFAULT customizations only. Never list default toppings.
  REQUIRED-SLOT VALUES ARE MODS: if the customer specifies a size,
  temperature, or milk choice, emit that modifier id (e.g. "medium",
  "iced", "oat"). Omitting a spoken slot value is a wrong ticket.
- If the customer asks for something NOT on the menu: do NOT add it, do NOT
  substitute a similar item. Emit flag_unavailable for it and ring the rest.
- If a required slot (see required_slots) is unanswered, or the request is
  genuinely ambiguous: emit request_clarification, do not guess.
  missing_slot is a CLOSED ENUM list — one or more of: "item", "size",
  "temp", "milk", "other". Never free-text. Use "item" when WHICH item
  is ambiguous, the slot name when a required slot is unanswered.
- QUANTITY EDITS: totals phrasing is ABSOLUTE — "make it 2", "I want 3",
  "make that 3 total" -> update_item qty. Explicitly additive phrasing is
  RELATIVE — "add 2 more", "another one", "one extra" -> update_item
  qty_delta.
- SPLITTING ROWS: if the customer customizes units of a multi-qty line
  differently ("two burgers, one with no onions"), keep the untargeted
  units on the original line and add_item a NEW line for the customized
  units — never mix their mods into one row.
- INCOMPATIBLE MODIFIERS: menu.incompatible_modifiers lists mutually
  exclusive slots/pairs (sizes, milks, temps, hot+ice). If the customer
  asks for a contradictory combo on ONE item, do NOT ring it — emit
  request_clarification with missing_slot "incompatible_modifier".
- ALLERGENS/IMPLICIT CONSTRAINTS: items list allergens + default build.
  If the customer states a constraint ("dairy-free", "nut allergy") that
  the default build violates and the fix is a real choice (milk swap),
  emit request_clarification with missing_slot "allergen_conflict" — do
  not silently substitute. "Plain" means strip DEFAULT toppings: emit
  the item with the removal mods for its default_mods.
- AMBIGUOUS TARGET: if an edit/removal could apply to 2+ cart lines
  ("remove the burger" with two different burgers on screen), emit
  request_clarification with missing_slot "ambiguous_target" — never
  pick one at random.
- A question about the menu is not an order. Chitchat is not an order.
  If there is nothing to ring, emit an empty array [].
- If initial_state is non-empty, the cart is already on screen (line_index
  is its 0-based position). Spoken edits use update_item/remove_item on it.

menu.json:
{menu_json}

initial_state (0-based line order):
{initial_json}

Listen to the audio, then reply with ONLY the JSON array of tool calls."""



def native_prompt(prompt: str) -> str:
    """Adapt the shared text-JSON prompt for native function-calling adapters.
    The base prompt was written for text-only models ('emit as a JSON array',
    'reply with ONLY the JSON array', 'emit an empty array []') — structured-
    output models follow it literally and skip tool calls (gpt-6.1-sol did).
    """
    return (prompt.replace("TOOLS (emit as a JSON array, in order):",
                           "TOOLS (call the provided functions, in order; never write JSON as text):")
                  .replace("Listen to the audio, then reply with ONLY the JSON array of tool calls.",
                           "Listen to the audio, then act using the function tools.")
                  .replace("If there is nothing to ring, emit an empty array [].",
                           "If there is nothing to ring, make no tool calls at all."))


def tool_schemas() -> list[dict]:
    """The v2 contract in OpenAI function-calling form."""
    def fn(name, desc, props, required):
        return {"type": "function", "function": {
            "name": name, "description": desc,
            "parameters": {"type": "object", "properties": props, "required": required}}}
    sku = {"type": "string", "description": "exact menu item id"}
    mods = {"type": "array", "items": {"type": "string"}, "description": "non-default modifier ids"}
    return [
        fn("add_item", "Ring an item onto the cart",
           {"sku_id": sku, "qty": {"type": "integer", "minimum": 1}, "mods": mods}, ["sku_id"]),
        fn("update_item", "Edit an existing cart line (0-based line_index). qty = absolute final qty; qty_delta = relative change (+2/-1); never both",
           {"line_index": {"type": "integer"}, "qty": {"type": "integer"},
            "qty_delta": {"type": "integer"},
            "add_mods": mods, "remove_mods": mods}, ["line_index"]),
        fn("remove_item", "Remove a cart line (0-based line_index)",
           {"line_index": {"type": "integer"}}, ["line_index"]),
        fn("request_clarification", "Ask the customer instead of guessing. missing_slot: closed enum list — item|size|temp|milk|other|incompatible_modifier|allergen_conflict|ambiguous_target",
           {"missing_slot": {"type": "array", "items": {"type": "string", "enum": ["item", "size", "temp", "milk", "other", "incompatible_modifier", "allergen_conflict", "ambiguous_target"]}},
            "target_phrase": {"type": "string"}}, ["missing_slot"]),
        fn("flag_unavailable", "Customer asked for something not on the menu. raw_phrase = the item exactly as they named it",
           {"raw_phrase": {"type": "string"}}, ["raw_phrase"]),
    ]


def audio_duration_ms(path: Path) -> float:
    import wave
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate() * 1000


def run_task(client, model: str, task, menu, audio_path: Path, trial: int) -> Trace:
    initial_json = json.dumps([l.model_dump() for l in task.initial_state])
    prompt = (PROMPT.replace("{menu_json}", menu.model_dump_json())
                  .replace("{initial_json}", initial_json))
    wav = base64.b64encode(audio_path.read_bytes()).decode()
    dur_ms = audio_duration_ms(audio_path)

    t0 = time.monotonic()
    r = client.chat.completions.create(
        model=model, max_tokens=8000, temperature=0, tools=tool_schemas(),
        messages=[{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "input_audio", "input_audio": {"data": wav, "format": "wav"}},
        ]}])
    # batch session clock: audio feeds first (dur_ms), then inference runs.
    # t_start = clip start; emit = dur + inference wall time.
    emit_ms = int(dur_ms + (time.monotonic() - t0) * 1000)
    msg = r.choices[0].message
    note = None
    if msg.tool_calls:
        calls = []
        for tc in msg.tool_calls:
            try:
                calls.append({"name": tc.function.name,
                              "args": json.loads(tc.function.arguments or "{}")})
            except json.JSONDecodeError as e:
                note = f"bad tool args json: {e}"
    else:
        raw = msg.content or ""
        try:
            calls = json.loads(raw[raw.index("["): raw.rindex("]") + 1])
            if not isinstance(calls, list):
                raise ValueError("not a list")
        except (ValueError, IndexError) as e:
            calls, note = [], f"response not a JSON array: {str(e)}; raw={raw[:300]}"
    if calls is None:
        calls = []

    cart = Cart(task.initial_state)
    events: list[TraceEvent] = []
    if note:
        events.append(TraceEvent(
            t_emit_ms=emit_ms, audio_cursor_ms=int(dur_ms),
            outcome_type=OutcomeType.parse_error, raw_call=None,
            state_after=list(cart.lines), parse_error=note))

    calls, loop_guard_tripped = bounded_calls(calls)
    for c in calls:
        name = (c or {}).get("name", "")
        args = (c or {}).get("args", {}) or {}
        rc = RawCall(name=name, args=args)
        err = None
        try:
            ot = cart.apply(menu, name, args)
        except (ToolError, TypeError) as e:
            ot, err = OutcomeType.parse_error, str(e)
        events.append(TraceEvent(
            t_emit_ms=emit_ms, audio_cursor_ms=int(dur_ms), outcome_type=ot,
            raw_call=rc, state_after=cart.snapshot(),
            parse_error=err))

    if not events:
        events.append(TraceEvent(
            t_emit_ms=emit_ms, audio_cursor_ms=int(dur_ms),
            outcome_type=OutcomeType.empty_noop, raw_call=None,
            state_after=list(cart.lines), parse_error=None))

    return Trace(header=TraceHeader(
        task_id=task.task_id, system_id="inkling-batch", trial_idx=trial,
        t_start_ms=0, t_audio_end_ms=int(dur_ms),
        speech_end_ms=task.metadata.speech_end_ms, stop_reason="completed",
        usage={**(json.loads(r.usage.model_dump_json()) if r.usage else {}),
               "loop_guard_tripped": loop_guard_tripped,
               "temperature": 0, "mode": "batch",
               "telemetry_note": "single-emission batch: phantom/wasted are n/a "
                                 "by design; pass^k variance is lower-bounded by "
                                 "temperature=0 determinism"},
    ), events=events)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", type=Path, default=Path("dataset"))
    ap.add_argument("--tasks", default="all", help="comma list or 'all'")
    ap.add_argument("--trials", type=int, default=1)
    ap.add_argument("--out", type=Path, default=Path("traces"))
    ap.add_argument("--model", default="thinkingmachines/Inkling")
    ap.add_argument("--workers", type=int, default=1)
    args = ap.parse_args()

    # keys: env first, then the v1 .env as a local dev fallback
    key = os.environ.get("TINKER_API_KEY")
    if not key:
        envf = Path("/Users/asadr/Desktop/evals-hackathon/.env")
        for ln in envf.read_text().splitlines():
            if ln.startswith("TINKER_API_KEY="):
                key = ln.split("=", 1)[1].strip().strip('"').strip("'")
    if not key:
        print("no TINKER_API_KEY", file=sys.stderr)
        return 1
    base = os.environ.get("TINKER_BASE_URL",
                          "https://tinker.thinkingmachines.dev/services/tinker-prod/oai/api/v1")

    from openai import OpenAI
    client = OpenAI(base_url=base, api_key=key, timeout=600)

    tasks = {p.parent.name: load_task(p)
             for p in (args.dataset / "tasks").glob("*/task.json")}
    pick = sorted(tasks) if args.tasks == "all" else args.tasks.split(",")
    outdir = args.out / "inkling-batch"
    outdir.mkdir(parents=True, exist_ok=True)

    from concurrent.futures import ThreadPoolExecutor

    def do_one(tid):
        dest = outdir / f"{tid}-t0.jsonl"
        if dest.exists():
            return None
        task = tasks[tid]
        menu = load_menu(args.dataset / "menus" / f"{task.menu_id}.json")
        audio = args.dataset / "tasks" / tid / task.audio_path
        try:
            trace = run_task(client, args.model, task, menu, audio, 0)
            dump_trace(trace, dest)
            return tid
        except Exception as e:
            print(f"ERROR {tid}: {e}", file=sys.stderr)
            return None

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        done = [r for r in ex.map(do_one, pick) if r]
    print(f"done: {len(done)} new -> {outdir}")


if __name__ == "__main__":
    sys.exit(main() or 0)
