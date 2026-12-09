"""CounterBench v2 — Gemini native-audio adapter (same 5-tool contract).

  python3 adapters/gemini_audio.py --tasks all --trials 1 --out traces/

Audio goes in as inline data; tool calls come out natively. Batch
semantics identical to the other adapters. usage.cost_components splits
text/audio input tokens using the API's modality breakdown when present,
estimating 32 audio tokens/sec otherwise.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cart import Cart, ToolError, bounded_calls  # noqa: E402
from schemas import (OutcomeType, RawCall, Trace, TraceEvent, TraceHeader,  # noqa: E402
                     dump_trace, load_menu, load_task)
from adapters.inkling_batch import native_prompt, PROMPT, audio_duration_ms  # noqa: E402
from adapters.keys import resolve_key  # noqa: E402

MODEL = "gemini-3.8-flash"  # hydrogen free tier = 20 req/day, exhausted; flash is the viable sweep entry  # frontier native audio; 3.8-flash cheap alt, 4-live streaming


def gemini_tools():
    """The v2 contract in Gemini function-declaration form."""
    def fn(name, desc, props, required):
        return {"name": name, "description": desc,
                "parameters": {"type": "OBJECT", "properties": props, "required": required}}
    sku = {"type": "STRING", "description": "exact menu item id"}
    mods = {"type": "ARRAY", "items": {"type": "STRING"}, "description": "non-default modifier ids"}
    return [
        fn("add_item", "Ring an item onto the cart",
           {"sku_id": sku, "qty": {"type": "INTEGER"}, "mods": mods}, ["sku_id"]),
        fn("update_item", "Edit an existing cart line (0-based line_index)",
           {"line_index": {"type": "INTEGER"}, "qty": {"type": "INTEGER"},
            "add_mods": mods, "remove_mods": mods}, ["line_index"]),
        fn("remove_item", "Remove a cart line (0-based line_index)",
           {"line_index": {"type": "INTEGER"}}, ["line_index"]),
        fn("request_clarification", "Ask the customer instead of guessing. missing_slot: closed enum list item|size|temp|milk|other",
           {"missing_slot": {"type": "ARRAY", "items": {"type": "STRING", "enum": ["item", "size", "temp", "milk", "other"]}},
            "target_phrase": {"type": "STRING"}}, ["missing_slot"]),
        fn("flag_unavailable", "Customer asked for something not on the menu",
           {"raw_phrase": {"type": "STRING"}}, ["raw_phrase"]),
    ]


def run_task(client, task, menu, audio_path: Path, trial: int) -> Trace:
    from google import genai
    from google.genai import types

    initial_json = json.dumps([l.model_dump() for l in task.initial_state])
    prompt = native_prompt(
        PROMPT.replace("{menu_json}", menu.model_dump_json())
              .replace("{initial_json}", initial_json))
    dur_ms = audio_duration_ms(audio_path)

    t0 = time.monotonic()
    r = None
    for attempt in range(6):
        try:
            r = client.models.generate_content(
                model=MODEL,
        contents=[types.Content(parts=[
            types.Part.from_text(text=prompt),
            types.Part.from_bytes(data=audio_path.read_bytes(), mime_type="audio/wav"),
        ])],
        config=types.GenerateContentConfig(
            temperature=0, tools=[types.Tool(function_declarations=gemini_tools())],
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True)),
        )
            break
        except Exception as e:
            if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
                time.sleep(12 * (attempt + 1))
                continue
            raise
    if r is None:
        raise RuntimeError("rate-limited beyond retries")
    infer_secs = time.monotonic() - t0
    emit_ms = int(dur_ms + infer_secs * 1000)

    calls, note = [], None
    try:
        for part in r.candidates[0].content.parts:
            if part.function_call is not None:
                fc = part.function_call
                calls.append({"name": fc.name, "args": dict(fc.args or {})})
    except (IndexError, AttributeError) as e:
        note = f"response parse: {e}"

    cart = Cart(task.initial_state)
    events: list[TraceEvent] = []
    if note and not calls:
        events.append(TraceEvent(
            t_emit_ms=emit_ms, audio_cursor_ms=int(dur_ms),
            outcome_type=OutcomeType.parse_error, raw_call=None,
            state_after=list(cart.lines), parse_error=note))
    calls, loop_guard_tripped = bounded_calls(calls)
    for c in calls:
        name, args = c.get("name", ""), c.get("args", {}) or {}
        # gemini returns ints as floats sometimes — normalize
        for k in ("qty", "line_index"):
            if k in args and args[k] is not None:
                args[k] = int(args[k])
        rc = RawCall(name=name, args=args)
        err = None
        try:
            ot = cart.apply(menu, name, args)
        except (ToolError, TypeError) as e:
            ot, err = OutcomeType.parse_error, str(e)
        events.append(TraceEvent(
            t_emit_ms=emit_ms, audio_cursor_ms=int(dur_ms), outcome_type=ot,
            raw_call=rc, state_after=cart.snapshot(), parse_error=err))
    if not events:
        events.append(TraceEvent(
            t_emit_ms=emit_ms, audio_cursor_ms=int(dur_ms),
            outcome_type=OutcomeType.empty_noop, raw_call=None,
            state_after=list(cart.lines), parse_error=None))

    # usage: modality split when available, else estimate audio at 32 tok/s
    um = getattr(r, "usage_metadata", None)
    text_in = audio_in = out_tok = 0
    if um:
        out_tok = getattr(um, "candidates_token_count", 0) or 0
        total_in = getattr(um, "prompt_token_count", 0) or 0
        details = getattr(um, "prompt_tokens_details", None) or []
        seen = False
        for d in details:
            mod = str(getattr(d, "modality", "")).upper()
            n = getattr(d, "token_count", 0) or 0
            if "AUDIO" in mod:
                audio_in, seen = n, True
            elif "TEXT" in mod:
                text_in, seen = text_in + n, True
        if not seen:
            audio_in = int(dur_ms / 1000 * 32)
            text_in = max(0, total_in - audio_in)
    return Trace(header=TraceHeader(
        task_id=task.task_id, system_id=f"gemini-{MODEL}", trial_idx=trial,
        t_start_ms=0, t_audio_end_ms=int(dur_ms),
        speech_end_ms=task.metadata.speech_end_ms, stop_reason="completed",
        usage={"temperature": 0, "model": MODEL, "mode": "batch",
               "loop_guard_tripped": loop_guard_tripped,
               "cost_components": {MODEL: {
                   "text_input_tokens": text_in, "audio_input_tokens": audio_in,
                   "output_tokens": out_tok}},
               "telemetry_note": "single-emission batch; audio tokens split via modality details or 32tok/s estimate"},
    ), events=events)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", type=Path, default=Path("dataset"))
    ap.add_argument("--tasks", default="all")
    ap.add_argument("--trials", type=int, default=1)
    ap.add_argument("--trial-offset", type=int, default=0)
    ap.add_argument("--out", type=Path, default=Path("traces"))
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    key = resolve_key("GEMINI_API_KEY")
    if not key:
        print("missing GEMINI_API_KEY")
        return 1
    from google import genai
    client = genai.Client(api_key=key)

    menus = {p.stem: load_menu(p) for p in (args.dataset / "menus").glob("*.json")}
    task_dirs = sorted((args.dataset / "tasks").glob("*/"))
    if args.tasks != "all":
        wanted = set(args.tasks.split(","))
        task_dirs = [d for d in task_dirs if d.name in wanted]

    from concurrent.futures import ThreadPoolExecutor
    jobs = []
    for d in task_dirs:
        task = load_task(d / "task.json")
        for trial in range(args.trial_offset, args.trial_offset + args.trials):
            jobs.append((task, menus[task.menu_id], d / task.audio_path, trial))

    outdir = args.out / f"gemini-{MODEL}"
    outdir.mkdir(parents=True, exist_ok=True)
    done = errs = 0

    def one(job):
        task, menu, audio, trial = job
        dest = outdir / f"{task.task_id}-t{trial}.jsonl"
        if dest.exists():
            return  # resumable — 429s make full re-runs wasteful
        tr = run_task(client, task, menu, audio, trial)
        dump_trace(tr, dest)

    with ThreadPoolExecutor(args.workers) as ex:
        futs = [ex.submit(one, job) for job in jobs]
        for f in futs:
            try:
                f.result()
                done += 1
            except Exception as e:
                errs += 1
                print(f"ERROR: {e}")
            if done % 10 == 0:
                print(f"  {done}/{len(jobs)}")
    print(f"done: {done} ok, {errs} errors -> {outdir}")
    return 0 if errs == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
