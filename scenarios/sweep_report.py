"""CounterBench v2 — sweep analysis for AUDIT_REPORT.md.

  python3 scenarios/sweep_report.py   ->  prints all audit tables

Every number comes from `regrade.py --json` rows (the only metrics
pipeline). This script pivots, never recomputes metric logic — except
McNemar/pass^k which reuse regrade's own functions.
"""
from __future__ import annotations

import json
import statistics
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from regrade import mcnemar_p, wilson  # noqa: E402


def load_rows() -> list[dict]:
    r = subprocess.run([sys.executable, str(ROOT / "regrade.py"), str(ROOT / "traces"),
                        "--dataset", str(ROOT / "dataset"), "--include-fixtures", "--json"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-500:]); sys.exit(1)
    return [x for x in json.loads(r.stdout)["rows"] if x["task_id"].startswith("s")]


def regime(tid: str) -> str:
    return "r" + tid.rsplit("-r", 1)[1]


def base(tid: str) -> str:
    return tid.rsplit("-r", 1)[0]


def nullmean(rs, key):
    v = [r[key] for r in rs if r[key] is not None]
    return (statistics.mean(v), len(v)) if v else (None, 0)


def main() -> None:
    rows = load_rows()
    by_regime: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_regime[regime(r["task_id"])].append(r)

    print("## per-regime table (trial 0 only, paired cells)")
    print("| regime | n | exact | CI95 | itemF1 (n) | modF1 (n) | tap | p50 ms | p95 ms | wasted | phantom | copout | guess | McNemar vs r0 |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    t0 = {rg: [r for r in rs if r["trial_idx"] == 0] for rg, rs in by_regime.items()}

    def exact_map(rg):
        return {base(r["task_id"]): r["exact"] for r in t0[rg]}

    ref = exact_map("r0")
    for rg in sorted(t0):
        rs = t0[rg]
        n = len(rs)
        k = sum(r["exact"] for r in rs)
        lo, hi = wilson(int(k), n)
        fi, ni = nullmean(rs, "item_f1")
        fm, nm = nullmean(rs, "mod_f1")
        lat = sorted(r["latency_ms"] for r in rs if r["latency_ms"] is not None)
        p50 = statistics.median(lat) if lat else 0
        p95 = lat[int(0.95 * (len(lat) - 1))] if lat else 0
        wv = [r["wasted_mutations"] for r in rs if r["wasted_mutations"] is not None]
        w = f"{statistics.mean(wv):.2f}" if wv else "n/a"
        phv = [r["phantom"] for r in rs if r["phantom"] is not None]
        ph = f"{sum(phv)/len(phv)*100:.0f}%" if phv else "n/a"
        cov = [r["cop_out"] for r in rs if r["cop_out"] is not None]
        co = f"{sum(cov)/len(cov)*100:.0f}%/n{len(cov)}" if cov else "n/a"
        guv = [r["guessed"] for r in rs if r["guessed"] is not None]
        gu = f"{sum(guv)/len(guv)*100:.0f}%/n{len(guv)}" if guv else "n/a"
        if rg == "r0":
            mc = "—"
        else:
            cur = exact_map(rg)
            both = [(ref[b], cur[b]) for b in ref if b in cur]
            a_only = sum(1 for x, y in both if x == 1.0 and y == 0.0)
            b_only = sum(1 for x, y in both if x == 0.0 and y == 1.0)
            mc = f"p={mcnemar_p(a_only, b_only):.3f} ({a_only}v{b_only})"
        print(f"| {rg} | {n} | {k/n*100:.0f}% | {lo*100:.0f}-{hi*100:.0f}% | "
              f"{f'{(fi or 0)*100:.0f} ({ni})'} | {f'{(fm or 0)*100:.0f} ({nm})'} | "
              f"{statistics.mean(r['tap_distance'] for r in rs):.2f} | {p50:.0f} | {p95:.0f} | "
              f"{w} | {ph} | {co} | {gu} | {mc} |")

    print("\n## pass^3 (r0, r2 — all 3 trials must pass)")
    print("| regime | tasks | pass^3 | per-task trials pass pattern |")
    print("|---|---|---|---|")
    for rg in ("r0", "r2"):
        rs = [r for r in by_regime[rg]]
        tasks: dict[str, dict[int, float]] = defaultdict(dict)
        for r in rs:
            tasks[r["task_id"]][r["trial_idx"]] = r["exact"]
        full = {t: v for t, v in tasks.items() if len(v) == 3}
        pk = sum(all(v[i] == 1.0 for i in (0, 1, 2)) for v in full.values()) / max(len(full), 1)
        pat = " ".join(f"{t.split('-')[0]}:{''.join(str(int(v[i])) for i in (0,1,2))}"
                       for t, v in sorted(full.items()))
        print(f"| {rg} | {len(full)} | {pk*100:.0f}% | {pat} |")

    print("\n## trial-0 failures (for autopsy)")
    fails = [r for r in rows if r["exact"] == 0.0]
    print(f"{len(fails)} failed rows / {len(rows)} total")
    bybase = defaultdict(list)
    for r in fails:
        bybase[base(r['task_id'])].append(f"{regime(r['task_id'])}/t{r['trial_idx']}")
    for b, v in sorted(bybase.items()):
        print(f"  {b}: {', '.join(sorted(v))}")


if __name__ == "__main__":
    main()
