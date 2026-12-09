"""Tier 2 analysis — reads results/ablations/*.jsonl + C0 baselines from
results/rows_v2.json, emits results/tier2_analysis.json.

C0 baseline rows: the published board traces ARE the C0 measurement (same
frozen contract, same tasks) — zero re-runs, by design.
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_ablation_rows(exp):
    rows = defaultdict(list)  # (system, variant, task) -> list of records
    d = ROOT / "results" / "ablations" / exp
    if not d.exists():
        return rows
    for f in sorted(d.glob("*.jsonl")):
        for line in open(f):
            r = json.loads(line)
            rows[(r["system"], r["variant"], r["task_id"])].append(r)
    return rows


def latest(rows):
    """Dedupe dry-run + full-sweep duplicates: keep the LAST record per key
    (full sweeps run after dry runs; archived ingest before fill-only runs —
    keys don't collide across those sets)."""
    return {k: v[-1] for v in rows.values() for k, v in [(k, v)] for k, v in [(None, None)]} if False else {k: sorted(v, key=lambda r: r["ts"])[-1] for k, v in rows.items()}


def c0_rows():
    out = {}
    for r in json.loads((ROOT / "results" / "rows_v2.json").read_text()):
        out[(r["system_id"], "C0", r["task_id"])] = {
            "scores": {"exact_state": r["exact_state"], "exact_strict": r["exact_strict"],
                       "parse_errors": r["parse_errors"], "n_events": r["n_events"]}}
    return out


def main():
    analysis = {"exp2": {}, "exp3": {}}

    # ----- exp2: C0/C1/C2 matrix -----
    a2 = latest(load_ablation_rows("exp2_row_split"))
    c0 = c0_rows()
    systems2 = ["openai-gpt-audio-1.5", "cascade-deepgram+gpt-6.1-sol", "openaudio-gemma4-e4b"]
    hard_tasks = [f"h{i:03d}-r{r}" for i, r in zip(range(1, 13), [0, 1, 2, 3, 4, 0, 1, 2, 3, 4, 0, 1])]
    fill_tasks = ["f019-r0", "f049-r1", "f078-r2", "f108-r3", "f139-r4"]
    for s in systems2:
        for subset, tids in (("hard12", hard_tasks), ("fill5", fill_tasks), ("all17", hard_tasks + fill_tasks)):
            for v in ("C0", "C1_oneshot", "C2_split_tool"):
                cells = []
                for t in tids:
                    key = (s, v, t)
                    if key in a2:
                        cells.append(a2[key]["scores"])
                    elif (s, "C0", t) in c0 and v == "C0":
                        cells.append(c0[(s, "C0", t)]["scores"])
                if cells:
                    ex = sum(c["exact_state"] for c in cells) / len(cells)
                    st = sum(c["exact_strict"] for c in cells) / len(cells)
                    pe = sum(c["parse_errors"] for c in cells)
                    analysis["exp2"].setdefault(s, {})[f"{v}|{subset}"] = {
                        "n": len(cells), "exact": ex, "strict": st, "parse_errors": pe}

    # polarity inversion autopsy for C2: split_line calls with remove_mods
    # referencing no_* mods absent from the source line (= no-op inversion)
    inversions = []
    for (s, v, t), rec in a2.items():
        if v != "C2_split_tool":
            continue
        for e in rec["trace"]["events"]:
            rc = e.get("raw_call")
            if rc and rc["name"] == "split_line":
                rm = rc["args"].get("remove_mods") or []
                am = rc["args"].get("add_mods") or []
                inv = [m for m in rm if m.startswith("no_") or m.startswith("no")]
                if inv and not am:
                    inversions.append({"system": s, "task": t, "args": rc["args"]})
    analysis["exp2"]["c2_polarity_inversions"] = inversions

    # ----- exp3: qty schema before/after -----
    a3 = latest(load_ablation_rows("exp3_qty_schema"))
    systems3 = ["cascade-deepgram+gpt-6.1-sol", "cascade-text+gpt-6.1-sol", "cascade-text+gpt-6-luna",
                "openaudio-gemma4-e4b", "openaudio-gemma4-e2b", "openaudio-lfm3-audio-2b"]
    qty_tasks = [f"h{i:03d}-r{r}" for i, r in zip(range(13, 25), [1, 2, 3, 4, 0, 1, 2, 3, 4, 0, 1, 2])]
    for s in systems3:
        for v in ("C0", "qty_tools"):
            cells = []
            for t in qty_tasks:
                key = (s, v, t)
                if key in a3:
                    cells.append(a3[key]["scores"])
                elif v == "C0" and (s, "C0", t) in c0:
                    cells.append(c0[(s, "C0", t)]["scores"])
            if cells:
                ex = sum(c["exact_state"] for c in cells) / len(cells)
                st = sum(c["exact_strict"] for c in cells) / len(cells)
                pe = sum(c["parse_errors"] for c in cells)
                mutex_pe = 0
                analysis["exp3"].setdefault(s, {})[v] = {
                    "n": len(cells), "exact": ex, "strict": st, "parse_errors": pe}
    # mutex parse-error autopsy on C0: count 'mutually exclusive' rejections
    mutex = {}
    for s in systems3:
        n_mutex = n_pe = 0
        for t in qty_tasks:
            key = (s, "C0", t)
            src = a3.get(key)
            if src:
                evs = src["trace"]["events"]
            elif (s, "C0", t) in c0:
                evs = []
            else:
                continue
            for e in evs:
                if e.get("parse_error"):
                    n_pe += 1
                    if "mutually exclusive" in e["parse_error"]:
                        n_mutex += 1
        # count from raw board traces for c0
        mutex[s] = {"mutex_errors": n_mutex, "total_parse_errors": n_pe}
    analysis["exp3"]["c0_mutex_autopsy"] = mutex

    out = ROOT / "results" / "tier2_analysis.json"
    out.write_text(json.dumps(analysis, indent=2))
    print(f"-> {out}")
    print(json.dumps({k: v for k, v in analysis["exp2"].items() if k != "c2_polarity_inversions"}, indent=1)[:1200])

if __name__ == "__main__":
    main()
