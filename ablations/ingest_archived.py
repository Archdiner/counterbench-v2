"""Ingest the archived Tier-1-ablation row_split 1-shot traces (commit 61765d5)
into the Tier 2 versioned format. Valid because the C1_oneshot prompt constant
is byte-identical to the one those traces were swept under (verified).

  python3 ablations/ingest_archived.py
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from regrade import load_pricing, per_trace_row  # noqa: E402
from schemas import load_menu, load_task, load_trace  # noqa: E402

ARCHIVED = {
    "traces/openaudio-gptaudio1.5-rowsplit-oneshot": "openai-gpt-audio-1.5",
    "traces/openaudio-gemma4e4b-rowsplit-oneshot": "openaudio-gemma4-e4b",
}

def main():
    menus = {p.stem: load_menu(p) for p in (ROOT / "dataset" / "menus").glob("*.json")}
    pricing = load_pricing()
    for d, system in ARCHIVED.items():
        out = ROOT / "results" / "ablations" / "exp2_row_split" / f"{system}.jsonl"
        out.parent.mkdir(parents=True, exist_ok=True)
        n = 0
        with open(out, "a") as fh:
            for tp in sorted((ROOT / d).glob("*.jsonl")):
                tid = tp.name.split("-t")[0]
                task = load_task(ROOT / "dataset" / "tasks" / tid / "task.json")
                tr = load_trace(tp)
                tr.header.system_id = f"{system}::C1_oneshot"
                row = per_trace_row(tr, task, menus[task.menu_id], pricing=pricing)
                rec = {"experiment": "exp2_row_split", "variant": "C1_oneshot",
                       "system": system, "task_id": tid, "trial": 0,
                       "ts": int(time.time()),
                       "archived_from": d,
                       "trace": json.loads(tr.model_dump_json()),
                       "scores": {k: row[k] for k in ("exact_state", "exact_strict", "item_f1",
                                                      "mod_f1", "parse_errors", "n_events",
                                                      "runaway", "latency_ms", "cost_usd")}}
                fh.write(json.dumps(rec) + "\n")
                n += 1
        print(f"{system}: ingested {n} archived C1 hard-task runs -> {out}")

if __name__ == "__main__":
    main()
