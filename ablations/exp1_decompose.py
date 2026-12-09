"""exp1 matched-oracle error decomposition — offline, from committed rows.

TotalError = MatchedOracleError + AcousticTax, computed per task pair:
  oracle_err  = oracle fails a task the cascade passes? no — decomposition is
  exact per-task: each task is (cascade_exact, oracle_exact) over {0,1}^2.
  acoustic tax on a task = oracle passes but cascade fails (pure acoustics).
  reasoning floor     = oracle fails (regardless of cascade) — the LLM ceiling.

Reported overall, per capability, per regime. McNemar tests whether the
acoustic tax is significant.

  python3 ablations/exp1_decompose.py -> json on stdout
"""
import json
import sys
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PAIRS = [
    ("sol", "cascade-deepgram+gpt-6.1-sol", "cascade-text+gpt-6.1-sol"),
    ("luna", "cascade-deepgram+gpt-6-luna", "cascade-text+gpt-6-luna"),
]
CAPS = ["row_split", "abs_rel_qty", "impossible_combo", "allergen_implicit",
        "ambiguous_target", "long_horizon"]


def mcnemar_p(b, c):
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    return min(1.0, 2 * sum(comb(n, i) for i in range(0, k + 1)) / 2 ** n)


def main():
    rows = json.loads((ROOT / "results" / "rows_v2.json").read_text())
    meta = {p.parent.name: json.load(open(p))["metadata"]
            for p in (ROOT / "dataset" / "tasks").glob("*/task.json")}

    out = {}
    for label, casc, oracle in PAIRS:
        cr = {r["task_id"]: r["exact_state"] for r in rows if r["system_id"] == casc}
        orc = {r["task_id"]: r["exact_state"] for r in rows if r["system_id"] == oracle}
        tasks = sorted(cr.keys() & orc.keys())

        def decompose(task_ids):
            both_pass = sum(1 for t in task_ids if cr[t] == 1 and orc[t] == 1)
            acoustic = sum(1 for t in task_ids if cr[t] == 0 and orc[t] == 1)   # oracle ok, cascade fails
            floor_both = sum(1 for t in task_ids if cr[t] == 0 and orc[t] == 0)  # both fail
            cascade_only = sum(1 for t in task_ids if cr[t] == 1 and orc[t] == 0)  # cascade passes, oracle fails (!)
            n = len(task_ids)
            return {
                "n": n,
                "cascade_exact": (both_pass + cascade_only) / n if n else 0,
                "oracle_exact": (both_pass + acoustic) / n if n else 0,
                "total_error": 1 - (both_pass + cascade_only) / n if n else 0,
                "oracle_error": 1 - (both_pass + acoustic) / n if n else 0,
                "acoustic_tax": acoustic / n if n else 0,
                "cascade_beats_oracle": cascade_only / n if n else 0,
                "both_fail": floor_both / n if n else 0,
                "mcnemar_p": mcnemar_p(acoustic, cascade_only),
                "discordant": [acoustic, cascade_only],
            }

        hard = [t for t in tasks if t.startswith("h")]
        fill = [t for t in tasks if t.startswith("f")]
        d = {"hard_overall": decompose(hard), "fill_overall": decompose(fill),
             "by_capability": {}, "by_regime": {}}
        for c in CAPS:
            sub = [t for t in hard if (meta.get(t, {}).get("capabilities") or [None])[0] == c]
            d["by_capability"][c] = decompose(sub)
        for r in range(5):
            sub = [t for t in fill if t.endswith(f"-r{r}")]
            d["by_regime"][f"R{r}"] = decompose(sub)
        out[label] = d
    print(json.dumps(out, indent=2))

if __name__ == "__main__":
    main()
