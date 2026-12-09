"""CounterBench v2 — Tier 1 statistical engine. Offline, deterministic.

  python3 stats.py                     # full run -> results/summary_v2.json
  python3 stats.py --rows /tmp/rows.json   # reuse pre-computed regrade rows

Computes over the re-scored committed traces (never re-inference):
  - exact_state / exact_strict / fill_exact_orderable per system per split
  - 95% Wilson CIs: hard capability cells (n=12) + overall hard (n=72)
  - 95% template-clustered bootstrap CIs for fill exact (10k resamples,
    seed=42, cluster = the 30 base template IDs shared across R0-R4 —
    resampling templates, not tasks, because the 5 regime renders of one
    template share gold logic and are NOT independent observations)
  - paired exact two-sided McNemar with Holm-Bonferroni correction across
    the key system comparisons, hard and fill splits separately
  - events/trace telemetry: median, p95, raw mean, and mean excluding
    circuit-breaker outliers (>MAX_EVENTS_PER_TASK events)
"""
from __future__ import annotations

import argparse
import json
import random
import re
import statistics
import sys
from math import comb, sqrt
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from cart import MAX_EVENTS_PER_TASK  # noqa: E402

# the 9 canonical leaderboard systems + the sol-oracle arm (10th, paired
# oracle analysis). dir name -> board system_id.
SYSTEM_DIRS = {
    "cascade-textoracle+gpt-6-luna": "cascade-text+gpt-6-luna",
    "openai-gpt-audio-1.5": "openai-gpt-audio-1.5",
    "cascade-deepgram+gpt-6.1-sol": "cascade-deepgram+gpt-6.1-sol",
    "cascade-deepgram+gpt-6-luna": "cascade-deepgram+gpt-6-luna",
    "inkling-batch": "inkling-batch",
    "openaudio-gemma4-e4b": "openaudio-gemma4-e4b",
    "openaudio-lfm3-audio-2b": "openaudio-lfm3-audio-2b",
    "openaudio-gemma4-e2b": "openaudio-gemma4-e2b",
    "openaudio-qwen25-omni-7b": "openaudio-qwen25-omni-7b",
    "cascade-textoracle+gpt-6.1-sol": "cascade-text+gpt-6.1-sol",
}
CANONICAL_9 = [s for d, s in SYSTEM_DIRS.items() if s != "cascade-text+gpt-6.1-sol"]

# fill negative-control noop tasks: excluded from fill_exact_orderable
# (3 per regime x 5 regimes — the f0x8/f0x9/f0x0 tail of each template block)
FILL_NOOP_TASKS = {f"f{n:03d}-r{r}" for r in range(5)
                   for n in range(28 + 30 * r, 31 + 30 * r)}

# requested key comparisons (ordered for Holm correction reporting)
MCNEMAR_PAIRS = [
    ("openai-gpt-audio-1.5", "cascade-deepgram+gpt-6.1-sol"),
    ("openai-gpt-audio-1.5", "cascade-text+gpt-6-luna"),
    ("cascade-deepgram+gpt-6.1-sol", "cascade-deepgram+gpt-6-luna"),
    ("openaudio-gemma4-e4b", "openaudio-gemma4-e2b"),
]

BOOT_RESAMPLES = 10_000
BOOT_SEED = 42


def fill_template_id(task_id: str) -> int | None:
    """f064-r2 -> template 4 (the 4th of the 30 base templates). The 30
    templates repeat across regimes in contiguous blocks of 30."""
    m = re.match(r"f(\d+)-r\d", task_id)
    if not m:
        return None
    return (int(m.group(1)) - 1) % 30 + 1


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    w = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (max(0.0, c - w), min(1.0, c + w))


def mcnemar_p(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    return min(1.0, 2 * sum(comb(n, i) for i in range(0, k + 1)) / 2 ** n)


def holm_bonferroni(pvals: list[float]) -> list[float]:
    """Holm-adjusted p-values, input order preserved."""
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvals[i]))
        adj[i] = running
    return adj


def clustered_bootstrap_exact(rows: list[dict], resamples: int = BOOT_RESAMPLES,
                              seed: int = BOOT_SEED) -> tuple[float, float]:
    """Percentile bootstrap CI for fill exact, resampling TEMPLATE clusters
    (all rows sharing a base template move together). One row per task here
    (k=1), so the resample unit is template -> its member rows."""
    clusters: dict[int, list[float]] = {}
    for r in rows:
        tid = fill_template_id(r["task_id"])
        if tid is not None:
            clusters.setdefault(tid, []).append(float(r["exact_state"]))
    keys = sorted(clusters)
    if not keys:
        return (0.0, 0.0)
    total_rows = sum(len(clusters[k]) for k in keys)
    rng = random.Random(seed)
    stats_out = []
    for _ in range(resamples):
        draw = [keys[rng.randrange(len(keys))] for _ in keys]
        vals = [x for k in draw for x in clusters[k]]
        stats_out.append(sum(vals) / len(vals))
    stats_out.sort()
    lo = stats_out[int(0.025 * resamples)]
    hi = stats_out[min(resamples - 1, int(0.975 * resamples))]
    return (lo, hi)


def load_rows() -> list[dict]:
    """Re-score every committed board trace through the current grader."""
    from regrade import load_pricing, per_trace_row
    from schemas import load_menu, load_task, load_trace
    menus = {p.stem: load_menu(p) for p in (ROOT / "dataset" / "menus").glob("*.json")}
    tasks = {p.parent.name: load_task(p)
             for p in (ROOT / "dataset" / "tasks").glob("*/task.json")}
    rows = []
    for d, sysid in SYSTEM_DIRS.items():
        for tp in sorted((ROOT / "traces" / d).glob("*.jsonl")):
            tid = tp.name.split("-t")[0]
            task = tasks.get(tid)
            if task is None or not tid.startswith(("h", "f")):
                continue  # spine calibration + wild probes aren't board tasks
            if task.metadata.audio_origin == "fixture":
                continue
            rows.append(per_trace_row(load_trace(tp), task, menus[task.menu_id],
                                      pricing=load_pricing()))
    return rows


def capability_of(task_id: str) -> str | None:
    meta = getattr(capability_of, "_meta", None)
    if meta is None:
        meta = {p.parent.name: json.load(open(p))["metadata"]
                for p in (ROOT / "dataset" / "tasks").glob("h*/task.json")}
        capability_of._meta = meta
    caps = meta.get(task_id, {}).get("capabilities") or []
    return caps[0] if caps else None


def compute(rows: list[dict]) -> dict:
    by_sys: dict[str, list[dict]] = {}
    for r in rows:
        by_sys.setdefault(r["system_id"], []).append(r)

    out = {"systems": {}, "mcnemar": {}, "meta": {
        "boot_resamples": BOOT_RESAMPLES, "boot_seed": BOOT_SEED,
        "max_events_per_task": MAX_EVENTS_PER_TASK,
        "fill_noop_tasks": sorted(FILL_NOOP_TASKS),
        "n_rows": len(rows)}}

    for sysid, rs in sorted(by_sys.items()):
        hard = [r for r in rs if r["task_id"].startswith("h")]
        fill = [r for r in rs if r["task_id"].startswith("f")]
        fill_ord = [r for r in fill if r["task_id"] not in FILL_NOOP_TASKS]

        def exact_stats(sub, key="exact_state"):
            n = len(sub)
            k = sum(r[key] for r in sub)
            lo, hi = wilson(int(k), n)
            return {"n": n, "exact": k / n if n else None, "wilson95": [lo, hi]}

        # per-capability hard cells
        caps: dict[str, dict] = {}
        for r in hard:
            c = capability_of(r["task_id"]) or "unknown"
            caps.setdefault(c, []).append(r)
        cap_cells = {}
        for c, crs in sorted(caps.items()):
            n, k = len(crs), sum(r["exact_state"] for r in crs)
            lo, hi = wilson(int(k), n)
            ks = sum(r["exact_strict"] for r in crs)
            cap_cells[c] = {"n": n, "exact": k / n, "wilson95": [lo, hi],
                            "exact_strict": ks / n}

        # events telemetry
        ev = [r["n_events"] for r in rs]
        ev_nonrun = [e for e, r in zip(ev, rs) if not r["runaway"]]
        ev_sorted = sorted(ev)
        n_runaway = sum(1 for r in rs if r["runaway"])
        events = {
            "mean": statistics.mean(ev) if ev else None,
            "mean_excl_runaway": statistics.mean(ev_nonrun) if ev_nonrun else None,
            "median": statistics.median(ev) if ev else None,
            "p95": ev_sorted[int(0.95 * (len(ev_sorted) - 1))] if ev_sorted else None,
            "max": max(ev) if ev else None,
            "n_runaway": n_runaway,
            "runaway_tasks": sorted({r["task_id"] for r in rs if r["runaway"]}),
        }

        blo, bhi = clustered_bootstrap_exact(fill)
        strict_n = len(rs)
        out["systems"][sysid] = {
            "hard": {**exact_stats(hard),
                     "exact_strict": (sum(r["exact_strict"] for r in hard) / len(hard)) if hard else None,
                     "capabilities": cap_cells},
            "fill": {**exact_stats(fill),
                     "exact_strict": (sum(r["exact_strict"] for r in fill) / len(fill)) if fill else None,
                     "exact_orderable": (sum(r["exact_state"] for r in fill_ord) / len(fill_ord)) if fill_ord else None,
                     "exact_orderable_strict": (sum(r["exact_strict"] for r in fill_ord) / len(fill_ord)) if fill_ord else None,
                     "n_orderable": len(fill_ord),
                     "bootstrap95": [blo, bhi]},
            "events": events,
            "parse_errors_total": sum(r["parse_errors"] for r in rs),
            "n_rows": strict_n,
        }

    # McNemar per pair per split, Holm correction within each split family
    for split in ("h", "f"):
        results = []
        for a, b in MCNEMAR_PAIRS:
            ra = {(r["task_id"], r["trial_idx"]): r["exact_state"]
                  for r in by_sys.get(a, []) if r["task_id"].startswith(split)}
            rb = {(r["task_id"], r["trial_idx"]): r["exact_state"]
                  for r in by_sys.get(b, []) if r["task_id"].startswith(split)}
            keys = ra.keys() & rb.keys()
            a_only = sum(1 for k in keys if ra[k] == 1.0 and rb[k] == 0.0)
            b_only = sum(1 for k in keys if ra[k] == 0.0 and rb[k] == 1.0)
            results.append({"a": a, "b": b, "split": split,
                            "n_paired": len(keys), "a_only": a_only, "b_only": b_only,
                            "p_raw": mcnemar_p(a_only, b_only)})
        adj = holm_bonferroni([r["p_raw"] for r in results])
        for r, p in zip(results, adj):
            r["p_holm"] = p
        out["mcnemar"][split] = results
    return out


def compute_baselines():
    """Deterministic sanity baselines through the real grader path.
    do-nothing: initial cart unmutated, zero flags.
    correct-flags-only: initial cart unmutated, oracle flags."""
    import json as _json
    from schemas import load_menu, load_task, CartLine
    from grader import exact_match
    menus = {p.stem: load_menu(p) for p in Path("dataset/menus").glob("*.json")}
    rows = _json.load(open("results/rows_v2.json"))
    tasks = sorted({r["task_id"] for r in rows})
    out = {}
    for name, emit_flags in (("do_nothing", False), ("correct_flags_only", True)):
        res = {"hard": [0, 0], "fill": [0, 0]}
        for tid in tasks:
            spec = _json.load(open(f"dataset/tasks/{tid}/task.json"))
            task = load_task(Path(f"dataset/tasks/{tid}/task.json"))
            menu = menus[spec["menu_id"]]
            final = [CartLine(**l) if isinstance(l, dict) else l for l in (spec.get("initial_state") or [])]
            flags = list(spec.get("expected_flags") or []) if emit_flags else []
            split = "hard" if tid.startswith("h") else "fill"
            res[split][0] += int(bool(exact_match(final, flags, task, menu)))
            res[split][1] += 1
        out[name] = {k: {"n": v[1], "exact": v[0] / v[1]} for k, v in res.items()}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=Path, help="pre-computed regrade rows JSON")
    ap.add_argument("--out", type=Path, default=ROOT / "results" / "summary_v2.json")
    args = ap.parse_args()

    if args.rows:
        rows = json.loads(args.rows.read_text())
    else:
        rows = load_rows()
    print(f"scored {len(rows)} rows across {len({r['system_id'] for r in rows})} systems")
    summary = compute(rows)
    summary["baselines"] = compute_baselines()
    args.out.parent.mkdir(exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2))
    rows_out = args.out.with_name("rows_v2.json")
    rows_out.write_text(json.dumps(rows))
    print(f"-> {args.out} + {rows_out}")

    # compact stdout digest
    print(f"\n{'system':38} {'hardExact':>10} {'hardStrict':>10} {'fillExact':>10} {'fillOrder':>10}")
    for s in CANONICAL_9 + ["cascade-text+gpt-6.1-sol"]:
        d = summary["systems"].get(s)
        if not d:
            continue
        print(f"{s:38} {d['hard']['exact']*100:>9.1f}% {d['hard']['exact_strict']*100:>9.1f}%"
              f" {d['fill']['exact']*100:>9.1f}% {d['fill']['exact_orderable']*100:>9.1f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())


# ---------- multi-trial stability (Lane A Day 2) ----------
# NOTE on semantics: all v2.0 systems run temp=0. k=3 here therefore measures
# EXECUTION stability (provider-side nondeterminism at fixed temperature,
# e.g. batching/numerics), not sampling variance. pass^3 answers: "is the
# published single-run number reproducible?" not "what is the sampling
# distribution?". A sampling-temperature variant would be a separate study.

def trial_stats(trial_rows):
    """trial_rows: list of {system_id, task_id, trial_idx, exact_state}.
    Returns per-system pass@1 (mean exactness across trials), pass^3
    (fraction of tasks exact in ALL trials), and flip rate (fraction of
    tasks with non-uniform outcomes across trials)."""
    from collections import defaultdict
    per = defaultdict(lambda: defaultdict(dict))
    for r in trial_rows:
        per[r["system_id"]][r["task_id"]][r["trial_idx"]] = r["exact_state"]
    out = {}
    for sid, tasks in per.items():
        pass1_vals, passk_hits, flips, n = [], 0, 0, 0
        kmax = 0
        for tid, trials in tasks.items():
            vals = list(trials.values())
            kmax = max(kmax, len(vals))
            pass1_vals.append(sum(vals) / len(vals))
            n += 1
            if len(vals) >= 2 and all(v == 1 for v in vals):
                passk_hits += 1
            if len(set(vals)) > 1:
                flips += 1
        out[sid] = {
            "n_tasks": n,
            "trials": kmax,
            "pass_at_1": round(sum(pass1_vals) / n, 4) if n else None,
            "pass_all": round(passk_hits / n, 4) if n else None,
            "flip_rate": round(flips / n, 4) if n else None,
        }
    return out
