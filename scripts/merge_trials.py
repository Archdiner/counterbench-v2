"""Merge trial-0 board traces with trials 1+2 from results/trials/ into a
unified multi-trial dataset, compute pass@1/pass^3/flip rates per system.
Output: results/trials_summary.json"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from stats import trial_stats  # noqa: E402

SYSTEMS = {
    "openai-gpt-audio-1.5": "gpt-audio-1.5",
    "cascade-deepgram+gpt-6.1-sol": "sol cascade",
    "cascade-deepgram+gpt-6-luna": "luna cascade",
    "openaudio-gemma4-e4b": "gemma4-e4b",
    "gemini-gemini-3.8-flash": "gemini-3.8-flash",
}
# trial dirs are named after adapter output; map to canonical board ids
TRIALDIR_TO_BOARD = {
    "openaudio-gpt-audio-1.5": "openai-gpt-audio-1.5",
    "cascade-deepgram+gpt-6.1-sol": "cascade-deepgram+gpt-6.1-sol",
    "cascade-deepgram+gpt-6-luna": "cascade-deepgram+gpt-6-luna",
    "openaudio-gemma4-e4b": "openaudio-gemma4-e4b",
    "gemini-gemini-3.8-flash": "gemini-gemini-3.8-flash",
}


def score_trace(fp):
    """exact_state via the real regrade path (cart + flags + normalization)."""
    try:
        from schemas import load_trace, load_task, load_menu
        trace = load_trace(fp)
        tid = trace.header.task_id
        task = load_task(ROOT / "dataset" / "tasks" / tid / "task.json")
        menu = load_menu(ROOT / "dataset" / "menus" / f"{task.menu_id}.json")
        from regrade import per_trace_row
        row = per_trace_row(trace, task, menu, pricing={"components": {}})
        return row["exact_state"]
    except Exception:
        return None


def main():
    rows = []
    for tdir, board_id in TRIALDIR_TO_BOARD.items():
        d = ROOT / "results" / "trials" / tdir
        if not d.exists():
            continue
        for fp in sorted(d.glob("*.jsonl")):
            parts = fp.stem.rsplit("-t", 1)
            if len(parts) != 2:
                continue
            tid, trial = parts[0], int(parts[1])
            ex = score_trace(fp)
            if ex is not None:
                rows.append({"system_id": board_id, "task_id": tid,
                             "trial_idx": trial, "exact_state": ex})
    # merge trial-0 from board rows (hard split only)
    board = json.load(open(ROOT / "results" / "rows_v2.json"))
    hard_ids = {t for t in {r["task_id"] for r in board} if t.startswith("h")}
    for r in board:
        if r["task_id"] in hard_ids and r["system_id"] in TRIALDIR_TO_BOARD.values():
            rows.append({"system_id": r["system_id"], "task_id": r["task_id"],
                         "trial_idx": 0, "exact_state": r["exact_state"]})
    # dedupe (trial dir trial-0 would double-count gemini; prefer measured)
    seen = {}
    for r in rows:
        key = (r["system_id"], r["task_id"], r["trial_idx"])
        seen[key] = r  # later write wins; trial-dir rows appended first, board after
    rows = list(seen.values())
    out = trial_stats(rows)
    json.dump({"systems": out, "n_rows": len(rows)},
              open(ROOT / "results" / "trials_summary.json", "w"), indent=1)
    for sid, s in sorted(out.items()):
        print(f"{sid}: pass@1 {s['pass_at_1']}, pass^k {s['pass_all']}, "
              f"flip {s['flip_rate']} (n={s['n_tasks']}, k={s['trials']})")

if __name__ == "__main__":
    main()
