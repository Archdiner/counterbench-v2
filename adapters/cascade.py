"""CounterBench v2 — cascade adapter: STT -> text LLM, same 5-tool contract.

  python3 adapters/cascade.py --tasks all --trials 1 --out traces/ \
      --stt scribe --llm gpt-4o

Batch semantics identical to inkling_batch: emit = audio duration +
STT wall time + LLM wall time. usage.cost_components carries BOTH the
STT audio seconds and the LLM tokens — this is the cost-to-outcome arm.
usage.stt_transcript is logged for autopsy auditability.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cart import Cart, ToolError  # noqa: E402
from schemas import (OutcomeType, RawCall, Trace, TraceEvent, TraceHeader,  # noqa: E402
                     dump_trace, load_menu, load_task)
from adapters.inkling_batch import PROMPT, tool_schemas, audio_duration_ms  # noqa: E402
from adapters.keys import resolve_key  # noqa: E402


def stt_scribe(audio_path: Path, key: str) -> tuple[str, float]:
    t0 = time.monotonic()
    with open(audio_path, "rb") as f:
        r = requests.post(
            "https://api.elevenlabs.io/v1/speech-to-text",
            headers={"xi-api-key": key},
            data={"model_id": "scribe_v2"},
            files={"file": (audio_path.name, f, "audio/wav")}, timeout=120)
    r.raise_for_status()
    return r.json().get("text", ""), time.monotonic() - t0


def stt_deepgram(audio_path: Path, key: str, keyterms: list[str] | None = None) -> tuple[str, float]:
    t0 = time.monotonic()
    kt = "".join("&keyterm=" + requests.utils.quote(k) for k in (keyterms or []))
    r = requests.post(
        "https://api.deepgram.com/v1/listen?model=nova-3&smart_format=true" + kt,
        headers={"Authorization": f"Token {key}", "Content-Type": "audio/wav"},
        data=audio_path.read_bytes(), timeout=120)
    r.raise_for_status()
    d = r.json()
    text = d["results"]["channels"][0]["alternatives"][0]["transcript"]
    return text, time.monotonic() - t0


STT = {
    "scribe": ("elevenlabs_scribe_v2", "ELEVENLABS_API_KEY", stt_scribe),
    "deepgram": ("deepgram_nova3_stt", "DEEPGRAM_API_KEY", stt_deepgram),
}


def run_task(client, llm: str, stt_name: str, task, menu, audio_path: Path, trial: int, keyterms=None) -> Trace:
    price_key, env_name, fn = STT[stt_name]
    key = resolve_key(env_name)
    if not key:
        raise SystemExit(f"missing {env_name}")

    initial_json = json.dumps([l.model_dump() for l in task.initial_state])
    prompt = (PROMPT.replace("{menu_json}", menu.model_dump_json())
                  .replace("{initial_json}", initial_json))
    dur_ms = audio_duration_ms(audio_path)

    transcript, stt_secs = fn(audio_path, key, keyterms) if stt_name == "deepgram" else fn(audio_path, key)
    t0 = time.monotonic()
    user_msg = f"Customer audio transcript (verbatim, may contain recognition errors):\n{transcript}"
    use_responses = llm.startswith("gpt-6")
    if use_responses:
        # gpt-6 family: function tools only via /v1/responses
        rtools = [{"type": "function", "name": t["function"]["name"],
                   "description": t["function"].get("description", ""),
                   "parameters": t["function"]["parameters"]} for t in tool_schemas()]
        r = client.responses.create(model=llm, reasoning={"effort": "low"}, tools=rtools,
            input=[{"role": "system", "content": prompt}, {"role": "user", "content": user_msg}])
    else:
        kwargs = dict(model=llm, temperature=0, tools=tool_schemas(), max_tokens=4000)
        r = client.chat.completions.create(**kwargs,
            messages=[{"role": "system", "content": prompt}, {"role": "user", "content": user_msg}])
    resolved_llm = getattr(r, "model", llm)
    llm_secs = time.monotonic() - t0
    emit_ms = int(dur_ms + (stt_secs + llm_secs) * 1000)

    calls, note = [], None
    if use_responses:
        for item in r.output or []:
            if getattr(item, "type", None) == "function_call":
                try:
                    calls.append({"name": item.name, "args": json.loads(item.arguments or "{}")})
                except json.JSONDecodeError as e:
                    note = f"bad tool args json: {e}"
        if not calls and note is None:
            note = f"no tool calls; output={str(getattr(r, 'output_text', ''))[:200]}"
        msg = None
    else:
        msg = r.choices[0].message
    if not use_responses:
        if msg.tool_calls:
            for tc in msg.tool_calls:
                try:
                    calls.append({"name": tc.function.name,
                                  "args": json.loads(tc.function.arguments or "{}")})
                except json.JSONDecodeError as e:
                    note = f"bad tool args json: {e}"
        else:
            note = f"no tool calls; content={str(msg.content)[:200]}"

    cart = Cart(task.initial_state)
    events: list[TraceEvent] = []
    if note and not calls:
        events.append(TraceEvent(
            t_emit_ms=emit_ms, audio_cursor_ms=int(dur_ms),
            outcome_type=OutcomeType.parse_error, raw_call=None,
            state_after=list(cart.lines), parse_error=note))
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
    llm_key = f"openai_{llm}"
    return Trace(header=TraceHeader(
        task_id=task.task_id, system_id=f"cascade-{stt_name}+{llm}", trial_idx=trial,
        t_start_ms=0, t_audio_end_ms=int(dur_ms),
        speech_end_ms=task.metadata.speech_end_ms, stop_reason="completed",
        usage={"temperature": 0, "mode": "batch",
               "stt_transcript": transcript,
               "stt_seconds": round(stt_secs, 2), "llm_seconds": round(llm_secs, 2),
               "resolved_models": {"stt": "deepgram_nova-3 (keyterms:%d)" % len(keyterms or []) if stt_name == "deepgram" else stt_name, "llm": resolved_llm},
               "cost_components": {
                   price_key: {"audio_seconds": dur_ms / 1000},
                   llm_key: {"input_tokens": (u.input_tokens if use_responses else u.prompt_tokens) if u else 0,
                             "output_tokens": (u.output_tokens if use_responses else u.completion_tokens) if u else 0}},
               "telemetry_note": "single-emission batch cascade; transcript logged for audit"},
    ), events=events)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", type=Path, default=Path("dataset"))
    ap.add_argument("--tasks", default="all")
    ap.add_argument("--trials", type=int, default=1)
    ap.add_argument("--out", type=Path, default=Path("traces"))
    ap.add_argument("--stt", choices=list(STT), default="deepgram")
    ap.add_argument("--llm", default="gpt-6.1-sol")  # frontier; gpt-6-luna cheap alt
    ap.add_argument("--keyterms", action="store_true")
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
        menu = menus[task.menu_id]
        for trial in range(args.trials):
            jobs.append((task, menu, d / task.audio_path, trial))

    keyterm_list = None
    if args.keyterms:
        keyterm_list = sorted({it.name.lower() for m in menus.values() for it in m.items})
    sysid = f"cascade-{args.stt}{'+kt' if args.keyterms else ''}+{args.llm}"
    outdir = args.out / sysid
    outdir.mkdir(parents=True, exist_ok=True)
    done = errs = 0

    def one(job):
        task, menu, audio, trial = job
        tr = run_task(client, args.llm, args.stt, task, menu, audio, trial, keyterm_list)
        dump_trace(tr, outdir / f"{task.task_id}-t{trial}.jsonl")

    with ThreadPoolExecutor(args.workers) as ex:
        futs = []
        for job in jobs:
            futs.append(ex.submit(one, job))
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
