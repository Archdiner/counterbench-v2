"""Ingest box-swept ablation traces into versioned jsonl rows.

  python3 ablations/ingest_box.py /tmp/t2-e4b [extract_dir2 ...]

Each extract dir contains openaudio-<name>::<contract>/ trace dirs as
produced by abl_sweep_box.sh. System name = dir before '::' minus the
'openaudio-' prefix mapping to canonical board ids.
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from regrade import load_pricing, per_trace_row  # noqa: E402
from schemas import load_menu, load_task, load_trace  # noqa: E402

# trace sysid prefix -> (canonical system, experiment lookup is by variant)
VARIANT_EXP = {"C1_oneshot": "exp2_row_split", "C2_split_tool": "exp2_row_split",
               "qty_tools": "exp3_qty_schema"}


def main():
    menus = {p.stem: load_menu(p) for p in (ROOT / "dataset" / "menus").glob("*.json")}
    pricing = load_pricing()
    for d in sys.argv[1:]:
        for sysdir in sorted(Path(d).iterdir()):
            if not sysdir.is_dir() or "::" not in sysdir.name:
                continue
            sysid_full, variant = sysdir.name.split("::", 1)
            # canonical system id: openaudio-gemma4-e4b etc (sysid already canonical)
            system = sysid_full
            exp = VARIANT_EXP[variant]
            out = ROOT / "results" / "ablations" / exp / f"{system}.jsonl"
            out.parent.mkdir(parents=True, exist_ok=True)
            n = 0
            with open(out, "a") as fh:
                for tp in sorted(sysdir.glob("*.jsonl")):
                    tid = tp.name.split("-t")[0]
                    try:
                        task = load_task(ROOT / "dataset" / "tasks" / tid / "task.json")
                    except Exception:
                        continue
                    tr = load_trace(tp)
                    tr.header.system_id = f"{system}::{variant}"
                    row = per_trace_row(tr, task, menus[task.menu_id], pricing=pricing)
                    rec = {"experiment": exp, "variant": variant, "system": system,
                           "task_id": tid, "trial": 0, "ts": int(time.time()),
                           "archived_from": str(sysdir),
                           "trace": json.loads(tr.model_dump_json()),
                           "scores": {k: row[k] for k in ("exact_state", "exact_strict", "item_f1",
                                                          "mod_f1", "parse_errors", "n_events",
                                                          "runaway", "latency_ms", "cost_usd")}}
                    fh.write(json.dumps(rec) + "\n")
                    n += 1
            print(f"{system} {variant}: ingested {n} -> {out}")

if __name__ == "__main__":
    main()
