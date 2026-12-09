"""CounterBench v2 — OpenAI audio adapter.

NOTE: this is the BATCH audio path (gpt-4o-audio-preview chat completions
with input_audio) — same emission semantics as inkling_batch. The true
Realtime API (websocket, streaming speech-to-speech) is future work:
it needs incremental t_emit per tool call to make phantom/wasted
meaningful, which is exactly what the batch path cannot measure.

  python3 adapters/openai_realtime.py --tasks all --trials 1 --out traces/
"""
from __future__ import annotations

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

MODEL = "gpt-audio-1.5"  # gpt-realtime-2.1/-mini reserved for streaming wire-up


def run_task(client, task, menu, audio_path: Path, trial: int) -> Trace:
    initial_json = json.dumps([l.model_dump() for l in task.initial_state])
    prompt = native_prompt(
        PROMPT.replace("{menu_json}", menu.model_dump_json())
              .replace("{initial_json}", initial_json))
    wav = base64.b64encode(audio_path.read_bytes()).decode()
    dur_ms = audio_duration_ms(audio_path)

    t0 = time.monotonic()
    r = client.chat.completions.create(
        model=MODEL, max_tokens=8000, temperature=0, tools=tool_schemas(),
        messages=[{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "input_audio", "input_audio": {"data": wav, "format": "wav"}},
        ]}])
    emit_ms = int(dur_ms + (time.monotonic() - t0) * 1000)

    msg = r.choices[0].message
    calls, note = [], None
    if msg.tool_calls:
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
            calls, note = [], f"response not a JSON array: {str(e)}; raw={raw[:200]}"

    cart = Cart(task.initial_state)
    events: list[TraceEvent] = []
    if note and not calls:
        events.append(TraceEvent(
            t_emit_ms=emit_ms, audio_cursor_ms=int(dur_ms),
            outcome_type=OutcomeType.parse_error, raw_call=None,
            state_after=list(cart.lines), parse_error=note))
    calls, loop_guard_tripped = bounded_calls(calls)
    for c in calls:
        name, args = (c or {}).get("name", ""), (c or {}).get("args", {}) or {}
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
    det = getattr(u, "prompt_tokens_details", None) if u else None
    audio_in = getattr(det, "audio_tokens", 0) or 0 if det else 0
    text_in = (u.prompt_tokens - audio_in) if u else 0
    return Trace(header=TraceHeader(
        task_id=task.task_id, system_id=f"openai-{MODEL}", trial_idx=trial,
        t_start_ms=0, t_audio_end_ms=int(dur_ms),
        speech_end_ms=task.metadata.speech_end_ms, stop_reason="completed",
        usage={"temperature": 0, "mode": "batch", "model": MODEL, "resolved_model": getattr(r, "model", MODEL),
               "loop_guard_tripped": loop_guard_tripped,
               "cost_components": {"openai_gpt-4o": {
                   "input_tokens": u.prompt_tokens if u else 0,
                   "output_tokens": u.completion_tokens if u else 0}},
               "telemetry_note": "single-emission batch; tokens priced at gpt-4o list — "
                                 "audio-preview token pricing may differ, verify before publishing"},
    ), events=events)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", type=Path, default=Path("dataset"))
    ap.add_argument("--tasks", default="all")
    ap.add_argument("--trials", type=int, default=1)
    ap.add_argument("--out", type=Path, default=Path("traces"))
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    import openai
    key = resolve_key("OPENAI_API_KEY")
    if not key:
        print("missing OPENAI_API_KEY")
        return 1
    client = openai.OpenAI(api_key=key)

    menus = {p.stem: load_menu(p) for p in (args.dataset / "menus").glob("*.json")}
    task_dirs = sorted((args.dataset / "tasks").glob("*/"))
    if args.tasks != "all":
        wanted = set(args.tasks.split(","))
        task_dirs = [d for d in task_dirs if d.name in wanted]

    from concurrent.futures import ThreadPoolExecutor
    jobs = []
    for d in task_dirs:
        task = load_task(d / "task.json")
        for trial in range(args.trials):
            jobs.append((task, menus[task.menu_id], d / task.audio_path, trial))

    outdir = args.out / f"openai-{MODEL}"
    outdir.mkdir(parents=True, exist_ok=True)
    done = errs = 0

    def one(job):
        task, menu, audio, trial = job
        tr = run_task(client, task, menu, audio, trial)
        dump_trace(tr, outdir / f"{task.task_id}-t{trial}.jsonl")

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
