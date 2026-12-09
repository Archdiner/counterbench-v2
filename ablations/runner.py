"""CounterBench v2 — Tier 2 ablation runner. Non-destructive, versioned.

  python3 ablations/runner.py --exp exp2_row_split --system openai-gpt-audio-1.5 \
      --variant C1_oneshot --tasks h001-r0,h002-r1 --trial 0

Every run appends ONE jsonl line to results/ablations/<exp>/<system>.jsonl:
  {experiment, variant, system, task_id, trial, ts, trace, scores}
Scores are the exact Tier 1 metrics (exact_state, exact_strict, n_events,
runaway flag) computed by regrade.per_trace_row at write time — no separate
scoring pass, no ambiguity about what was measured.

GPU systems (openaudio-*) are never run locally: --manifest writes the work
list for the box-side sweep instead.
"""
from __future__ import annotations

import argparse
import getpass
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ablations.contracts import CONTRACTS  # noqa: E402
from regrade import load_pricing, per_trace_row  # noqa: E402
from schemas import load_menu, load_task  # noqa: E402

DATASET = ROOT / "dataset"
OUT = ROOT / "results" / "ablations"

ROW_SPLIT_TASKS = [f"h{i:03d}-r{r}" for i, r in zip(
    range(1, 13), [0, 1, 2, 3, 4, 0, 1, 2, 3, 4, 0, 1])]
FILL_ROWSPLIT_TASKS = ["f019-r0", "f049-r1", "f078-r2", "f108-r3", "f139-r4"]
ABS_REL_QTY_TASKS = [f"h{i:03d}-r{r}" for i, r in zip(
    range(13, 25), [1, 2, 3, 4, 0, 1, 2, 3, 4, 0, 1, 2])]

EXPERIMENTS = {
    "exp2_row_split": {
        "tasks": ROW_SPLIT_TASKS + FILL_ROWSPLIT_TASKS,
        "variants": ["C0", "C1_oneshot", "C2_split_tool"],
        "systems": ["openai-gpt-audio-1.5", "cascade-deepgram+gpt-6.1-sol",
                    "openaudio-gemma4-e4b"],
    },
    "exp3_qty_schema": {
        "tasks": ABS_REL_QTY_TASKS,
        "variants": ["C0", "qty_tools"],
        "systems": ["cascade-deepgram+gpt-6.1-sol", "cascade-text+gpt-6.1-sol",
                    "cascade-text+gpt-6-luna",
                    "openaudio-gemma4-e4b", "openaudio-gemma4-e2b",
                    "openaudio-lfm3-audio-2b"],
    },
}

HOSTED_OPENAUDIO = {"openai-gpt-audio-1.5": "gpt-audio-1.5"}
HOSTED_CASCADE = {
    "cascade-deepgram+gpt-6.1-sol": ("deepgram", "gpt-6.1-sol"),
    "cascade-text+gpt-6.1-sol": ("text", "gpt-6.1-sol"),
    "cascade-text+gpt-6-luna": ("text", "gpt-6-luna"),
}
GPU_SYSTEMS = {
    "openaudio-gemma4-e4b": "google/gemma-4-E4B-it",
    "openaudio-gemma4-e2b": "google/gemma-4-E2B-it",
    "openaudio-lfm3-audio-2b": "LiquidAI/LFM3-Audio-2B",
}
# note: gemma hf ids corrected at box time — these keys are what matters here


def openai_client():
    import os
    from openai import OpenAI
    sys.path.insert(0, str(ROOT / "adapters"))
    from adapters.keys import resolve_key
    return OpenAI(api_key=resolve_key("OPENAI_API_KEY"), timeout=600, max_retries=2)


def score_line(trace, task, menu, pricing):
    row = per_trace_row(trace, task, menu, pricing=pricing)
    return {k: row[k] for k in ("exact_state", "exact_strict", "item_f1", "mod_f1",
                                "parse_errors", "n_events", "runaway", "latency_ms",
                                "cost_usd")}


def run_hosted(exp, system, variant, tasks, trial, client):
    contract = CONTRACTS[variant]
    menus = {p.stem: load_menu(p) for p in (DATASET / "menus").glob("*.json")}
    pricing = load_pricing()
    out_path = OUT / exp / f"{system}.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if system in HOSTED_OPENAUDIO:
        from adapters.open_audio import run_task as audio_run
        runner = lambda task, menu, wav: audio_run(  # noqa: E731
            client, HOSTED_OPENAUDIO[system], task, menu, wav, trial,
            system, False, None, contract=contract)
    elif system in HOSTED_CASCADE:
        from adapters.cascade import run_task as casc_run
        stt, llm = HOSTED_CASCADE[system]
        runner = lambda task, menu, wav: casc_run(  # noqa: E731
            client, llm, stt, task, menu, wav, trial, contract=contract)
    else:
        raise SystemExit(f"{system} is not a hosted system — use --manifest for GPU")

    n = 0
    with open(out_path, "a") as fh:
        for tid in tasks:
            task = load_task(DATASET / "tasks" / tid / "task.json")
            menu = menus[task.menu_id]
            wav = DATASET / "tasks" / tid / task.audio_path
            trace = runner(task, menu, wav)
            # re-stamp system id with variant tag for downstream separation
            trace.header.system_id = f"{system}::{variant}"
            rec = {"experiment": exp, "variant": variant, "system": system,
                   "task_id": tid, "trial": trial, "ts": int(time.time()),
                   "trace": json.loads(trace.model_dump_json()),
                   "scores": score_line(trace, task, menu, pricing)}
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            s = rec["scores"]
            print(f"  {tid}: exact={int(s['exact_state'])} strict={int(s['exact_strict'])} "
                  f"events={s['n_events']} pe={s['parse_errors']} "
                  f"${(s['cost_usd'] or 0):.4f}")
            n += 1
    print(f"-> {out_path} (+{n} runs)")
    return out_path


def write_manifest(exp, system, variant, tasks, trial):
    """GPU work list consumed by the box-side sweep (phase 4)."""
    out = OUT / exp / f"manifest.{system}.{variant}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    rec = {"experiment": exp, "system": system, "variant": variant,
           "hf_model": GPU_SYSTEMS[system], "tasks": tasks, "trial": trial}
    out.write_text(json.dumps(rec, indent=2))
    print(f"-> {out}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp", required=True, choices=list(EXPERIMENTS))
    ap.add_argument("--system", required=True)
    ap.add_argument("--variant", required=True)
    ap.add_argument("--tasks", help="comma-separated subset; default = full exp list")
    ap.add_argument("--trial", type=int, default=0)
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    exp = EXPERIMENTS[args.exp]
    if args.list:
        print(json.dumps(exp, indent=2))
        return 0
    if args.system not in exp["systems"]:
        raise SystemExit(f"{args.system} not in {args.exp} matrix: {exp['systems']}")
    if args.variant not in exp["variants"]:
        raise SystemExit(f"{args.variant} not in {args.exp} variants: {exp['variants']}")
    tasks = args.tasks.split(",") if args.tasks else exp["tasks"]
    unknown = [t for t in tasks if t not in exp["tasks"]]
    if unknown:
        raise SystemExit(f"tasks outside experiment subset: {unknown}")

    if args.system in GPU_SYSTEMS:
        write_manifest(args.exp, args.system, args.variant, tasks, args.trial)
        return 0

    print(f"{args.exp} | {args.system} | {args.variant} | {len(tasks)} tasks")
    run_hosted(args.exp, args.system, args.variant, tasks, args.trial, openai_client())
    return 0


if __name__ == "__main__":
    sys.exit(main())
