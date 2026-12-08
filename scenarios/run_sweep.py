"""CounterBench v2 — parallel calibration sweep driver.

  python3 scenarios/run_sweep.py --workers 6

Runs the reference adapter across the 50-cell spine (k=1) plus two extra
trials on R0 and R2 (pass^3 variance), wiping stale same-name traces first.
Metrics are NEVER computed here — regrade.py owns numbers.
"""
from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from adapters.inkling_batch import run_task  # noqa: E402
from schemas import dump_trace, load_menu, load_task  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out", type=Path, default=ROOT / "traces")
    args = ap.parse_args()

    import os
    key = os.environ.get("TINKER_API_KEY")
    if not key:
        for ln in Path("/Users/asadr/Desktop/evals-hackathon/.env").read_text().splitlines():
            if ln.startswith("TINKER_API_KEY="):
                key = ln.split("=", 1)[1].strip().strip('"').strip("'")
    base = os.environ.get("TINKER_BASE_URL",
                          "https://tinker.thinkingmachines.dev/services/tinker-prod/oai/api/v1")
    from openai import OpenAI
    client = OpenAI(base_url=base, api_key=key, timeout=600, max_retries=2)
    model = "thinkingmachines/Inkling"

    ds = ROOT / "dataset"
    tasks = {p.parent.name: load_task(p) for p in (ds / "tasks").glob("*/task.json")}
    spine = sorted(t for t in tasks if t.startswith("s") and "-r" in t)

    # work units: (task_id, trial). k=1 everywhere + trials 1,2 on r0/r2
    units = [(t, 0) for t in spine]
    units += [(t, tr) for t in spine if t.endswith(("-r0", "-r2")) for tr in (1, 2)]
    print(f"{len(units)} calls queued across {len(spine)} tasks")

    outdir = args.out / "inkling-batch"
    outdir.mkdir(parents=True, exist_ok=True)
    for stale in outdir.glob("s*-t*.jsonl"):
        stale.unlink()  # stale pre-enum traces would corrupt calibration

    def one(unit):
        tid, trial = unit
        task = tasks[tid]
        menu = load_menu(ds / "menus" / f"{task.menu_id}.json")
        audio = ds / "tasks" / tid / task.audio_path
        trace = run_task(client, model, task, menu, audio, trial)
        dump_trace(trace, outdir / f"{tid}-t{trial}.jsonl")
        return unit

    t0 = time.time()
    done, errs = 0, []
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(one, u): u for u in units}
        for f in as_completed(futs):
            u = futs[f]
            try:
                f.result()
                done += 1
            except Exception as e:
                errs.append((u, str(e)[:200]))
            if (done + len(errs)) % 10 == 0:
                print(f"  {done + len(errs)}/{len(units)} ({time.time()-t0:.0f}s)")
    print(f"done: {done} ok, {len(errs)} errors in {time.time()-t0:.0f}s")
    for u, e in errs:
        print(f"  ERROR {u}: {e}")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
