"""CounterBench v2 — reusable OpenAI-compatible audio adapter.

For any server that speaks the OpenAI chat-completions audio contract —
self-hosted vLLM on Akash, together/fireworks hosted endpoints, or future
open weight runs. Same native_prompt() + 5-tool schema as gpt-audio-1.5.

  python3 adapters/open_audio.py --base-url http://host:8000/v1 \
      --model liquid/LFM3-Audio-2B --name lfm3-audio-2b --tasks all

  # models without native tools support in vLLM:
  python3 adapters/open_audio.py ... --text-tool-fallback

  # self-hosted cost accounting (lease rate at deploy time):
  python3 adapters/open_audio.py ... --gpu-hourly-usd 0.74

Cost: hosted pricing keys rarely exist for open models — when
--gpu-hourly-usd is passed, the adapter measures wall-clock inference
time per clip and writes cost_override_usd into usage so regrade.py
computes $/1k verified orders honestly. Otherwise cost is n/a.
"""
from __future__ import annotations

import re

import argparse
import base64
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cart import Cart, ToolError, bounded_calls  # noqa: E402
from schemas import (OutcomeType, RawCall, Trace, TraceEvent, TraceHeader,  # noqa: E402
                     dump_trace, load_menu, load_task)
from adapters.inkling_batch import native_prompt, PROMPT, tool_schemas, audio_duration_ms  # noqa: E402
from adapters.keys import resolve_key  # noqa: E402


ROW_SPLIT_ONESHOT = """

WORKED EXAMPLE — splitting a row (follow this pattern exactly):
The cart already contains [{"sku_id": "double_smash", "qty": 2, "mods": []}]
and the customer says: "actually, one of those with no onions."
Correct emission, two calls:
  update_item(line_index 0, qty 1)                       <- untargeted unit stays
  add_item(double_smash, qty 1, mods ["no_onions"])      <- customized unit gets its OWN line
WRONG: putting no_onions on the original line, or reducing the quantity
without creating the second line. Whenever units of a multi-qty line are
customized differently, the customized units ALWAYS move to their own new
line via add_item, and the original line shrinks to the untargeted count.
"""


def lean_native_prompt(native: str) -> str:
    """Native-tools prompt for vLLM serving: the tool schemas arrive through the
    chat template (tools=[...] payload), so the inline TOOLS enumeration is
    redundant — and worse, small models pattern-match its echo-able phrasing
    ("emit tool calls") into literal function names. Strip the block and
    rewrite the mission line without echo-able verbs."""
    import re as _re
    out = native.replace(
        "Your ONLY job: emit tool calls that build/edit the on-screen cart.",
        "Your ONLY job: build and edit the on-screen cart by calling the "
        "provided functions.")
    # drop the inline TOOLS enumeration — schemas ride the template
    out = _re.sub(r"TOOLS \(call the provided functions[^\n]*\n(?:  \{[^\n]*\n)+",
                  "", out)
    return out


def parse_text_tool_calls(raw: str) -> tuple[list, str | None]:
    """--text-tool-fallback path: parse whatever tool-call text the model emits.
    Two formats, tried in order:
      1. the JSON-array contract from the base PROMPT (instruction-following models)
      2. <tool_call><function=name>{json args}</function></tool_call> blocks —
         the trained emission format of the LiquidAI LFM family (and similar).
    Reasoning-model <think>...</think> blocks are stripped first — they carry
    no calls and only pollute both parsers."""
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()

    # format 2 first: trained-format markers are unambiguous when present
    tc = re.findall(r"<tool_call>\s*<function=([^>\n]+)>(.*?)</function>\s*</tool_call>",
                    raw, flags=re.DOTALL)
    if tc:
        calls, bad = [], 0
        for name, argtext in tc:
            argtext = argtext.strip()
            if "<parameter=" in argtext:
                # qwen3-coder style: <parameter=key>value</parameter> — values are
                # strings, coerced via json.loads where possible ("0" -> 0)
                args = {}
                for pk, pv in re.findall(r"<parameter=([^>\n]+)>(.*?)</parameter>",
                                         argtext, flags=re.DOTALL):
                    pv = pv.strip()
                    try:
                        args[pk.strip()] = json.loads(pv)
                    except ValueError:
                        args[pk.strip()] = pv
                calls.append({"name": name.strip(), "args": args})
                continue
            try:
                calls.append({"name": name.strip(),
                              "args": json.loads(argtext or "{}")})
            except ValueError:
                bad += 1
        if calls:
            note = f"{bad} tool_call args unparsable" if bad else None
            return calls, note

    # format 1: json array, tolerating markdown fences and prose
    raw2 = raw.strip()
    if raw2.startswith("```"):
        raw2 = raw2.split("```")[1]
        if raw2.startswith("json"):
            raw2 = raw2[4:]
    try:
        if "[" in raw2 and "]" in raw2:
            calls = json.loads(raw2[raw2.index("["): raw2.rindex("]") + 1])
            if isinstance(calls, list):
                return calls, None
    except (ValueError, IndexError):
        pass
    return [], f"response not a JSON array; raw={raw[-200:]}"


def run_task(client, model: str, task, menu, audio_path: Path, trial: int,
             sysid: str, text_fallback: bool, gpu_hourly: float | None,
             oneshot_rowsplit: bool = False, contract=None) -> Trace:
    initial_json = json.dumps([l.model_dump() for l in task.initial_state])
    base = PROMPT.replace("{menu_json}", menu.model_dump_json()) \
                 .replace("{initial_json}", initial_json)
    # native-tools models get the rewritten prompt + real tool schemas;
    # fallback models get the original text-JSON contract verbatim
    if contract is not None:
        base = contract.transform_prompt(base)
    prompt = base if text_fallback else lean_native_prompt(native_prompt(base))
    if oneshot_rowsplit:
        prompt += ROW_SPLIT_ONESHOT
    wav = base64.b64encode(audio_path.read_bytes()).decode()
    dur_ms = audio_duration_ms(audio_path)

    t0 = time.monotonic()
    kwargs = dict(model=model, max_tokens=8000, temperature=0,
                  messages=[{"role": "user", "content": [
                      {"type": "text", "text": prompt},
                      {"type": "input_audio", "input_audio": {"data": wav, "format": "wav"}},
                  ]}])
    if not text_fallback:
        kwargs["tools"] = contract.schemas() if contract is not None else tool_schemas()
    try:
        r = client.chat.completions.create(**kwargs)
    except Exception as e:
        # surface the provider error INSIDE the trace rather than crashing
        # the sweep — a 400 on one clip must not kill 200 others
        err = str(e)[:300]
        emit_ms = int(dur_ms + (time.monotonic() - t0) * 1000)
        return Trace(header=TraceHeader(
            task_id=task.task_id, system_id=sysid, trial_idx=trial,
            t_start_ms=0, t_audio_end_ms=int(dur_ms),
            speech_end_ms=task.metadata.speech_end_ms, stop_reason="error",
            usage={"temperature": 0, "mode": "batch", "api_error": err},
        ), events=[TraceEvent(
            t_emit_ms=emit_ms, audio_cursor_ms=int(dur_ms),
            outcome_type=OutcomeType.parse_error, raw_call=None,
            state_after=list(task.initial_state), parse_error=f"api error: {err}")])

    inference_secs = time.monotonic() - t0
    emit_ms = int(dur_ms + inference_secs * 1000)

    msg = r.choices[0].message
    calls, note = [], None
    if not text_fallback and msg.tool_calls:
        for tc in msg.tool_calls:
            try:
                calls.append({"name": tc.function.name,
                              "args": json.loads(tc.function.arguments or "{}")})
            except json.JSONDecodeError as e:
                note = f"bad tool args json: {e}"
    else:
        # fallback mode always parses text; native mode falls back to it
        # when a model ignores the tools kwarg entirely
        calls, note = parse_text_tool_calls(msg.content or "")
        if not text_fallback and calls:
            note = (note or "") + " [native model emitted text-json anyway]"

    cart = contract.cart(task.initial_state) if contract is not None else Cart(task.initial_state)
    events: list[TraceEvent] = []
    if note and not calls and "api error" not in (note or ""):
        events.append(TraceEvent(
            t_emit_ms=emit_ms, audio_cursor_ms=int(dur_ms),
            outcome_type=OutcomeType.parse_error, raw_call=None,
            state_after=list(cart.lines), parse_error=note))
    calls, loop_guard_tripped = bounded_calls(calls)
    for c in calls:
        if not isinstance(c, dict):
            continue
        name, args = c.get("name", ""), c.get("args", {}) or {}
        if not isinstance(args, dict):
            args = {}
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

    u = r.usage
    usage = {"temperature": 0, "mode": "batch", "model": model,
             "loop_guard_tripped": loop_guard_tripped,
             "resolved_model": getattr(r, "model", model),
             "inference_seconds": round(inference_secs, 2),
             "cost_components": {sysid: {
                 "input_tokens": getattr(u, "prompt_tokens", 0) if u else 0,
                 "output_tokens": getattr(u, "completion_tokens", 0) if u else 0}},
             "telemetry_note": "open-compatible batch; tokens logged but typically "
                               "unpriced — use --gpu-hourly-usd for self-hosted cost"}
    if gpu_hourly is not None:
        # honest self-hosted cost: wall-clock inference seconds at lease rate.
        # NOTE this lower-bounds true cost — no idle-time between clips counted
        usage["cost_override_usd"] = round(inference_secs / 3600 * gpu_hourly, 8)
        usage["cost_basis"] = f"inference wall-clock at ${gpu_hourly}/gpu-hr"
    return Trace(header=TraceHeader(
        task_id=task.task_id, system_id=sysid, trial_idx=trial,
        t_start_ms=0, t_audio_end_ms=int(dur_ms),
        speech_end_ms=task.metadata.speech_end_ms, stop_reason="completed",
        usage=usage,
    ), events=events)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--name", required=True, help="trace dir suffix, e.g. lfm3-audio-2b")
    ap.add_argument("--api-key-env", default="",
                    help="env var holding the key; empty = no auth header (self-hosted)")
    ap.add_argument("--oneshot-rowsplit", action="store_true",
                    help="ablation: append a 1-shot row-decomposition example to the prompt")
    ap.add_argument("--text-tool-fallback", action="store_true",
                    help="model lacks native tools support — use text-JSON contract")
    ap.add_argument("--gpu-hourly-usd", type=float, default=None,
                    help="self-hosted lease rate for honest cost accounting")
    ap.add_argument("--dataset", type=Path, default=Path("dataset"))
    ap.add_argument("--tasks", default="all")
    ap.add_argument("--trials", type=int, default=1)
    ap.add_argument("--trial-offset", type=int, default=0)
    ap.add_argument("--out", type=Path, default=Path("traces"))
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--contract", default=None,
                    choices=["C0", "C1_oneshot", "C2_split_tool", "qty_tools"],
                    help="Tier 2 ablation contract; default = frozen v2 baseline")
    args = ap.parse_args()

    import openai
    key = resolve_key(args.api_key_env) if args.api_key_env else None
    if args.api_key_env and not key:
        print(f"missing {args.api_key_env}")
        return 1
    client = openai.OpenAI(base_url=args.base_url, api_key=key or "none",
                           timeout=600, max_retries=2)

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

    contract = None
    if args.contract:
        from ablations.contracts import CONTRACTS
        contract = CONTRACTS[args.contract]
    sysid = f"openaudio-{args.name}" + (f"::{args.contract}" if args.contract else "")
    outdir = args.out / sysid
    outdir.mkdir(parents=True, exist_ok=True)
    done = errs = 0

    def one(job):
        nonlocal done, errs
        task, menu, audio, trial = job
        try:
            tr = run_task(client, args.model, task, menu, audio, trial,
                          sysid, args.text_tool_fallback, args.gpu_hourly_usd,
                          oneshot_rowsplit=args.oneshot_rowsplit, contract=contract)
            dump_trace(tr, outdir / f"{task.task_id}-t{trial}.jsonl")
            done += 1
        except Exception as e:
            errs += 1
            print(f"ERROR {task.task_id}: {e}", file=sys.stderr)

    with ThreadPoolExecutor(args.workers) as ex:
        list(ex.map(one, jobs))
    print(f"done: {done} ok, {errs} errors -> {outdir}")
    return 0 if errs == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
