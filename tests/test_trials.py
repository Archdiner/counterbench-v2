"""Unit tests for multi-trial stability metrics in stats.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from stats import trial_stats  # noqa: E402


def _rows(sid, outcomes):
    """outcomes: {task_id: [trial0, trial1, trial2]}"""
    rows = []
    for tid, vals in outcomes.items():
        for i, v in enumerate(vals):
            rows.append({"system_id": sid, "task_id": tid, "trial_idx": i, "exact_state": v})
    return rows


def test_stable_system_pass_all():
    rows = _rows("sys", {"h001": [1, 1, 1], "h002": [0, 0, 0]})
    s = trial_stats(rows)["sys"]
    assert s["pass_at_1"] == 0.5
    assert s["pass_all"] == 0.5  # h001 exact in all 3
    assert s["flip_rate"] == 0.0


def test_flaky_system_drops_pass_all():
    rows = _rows("sys", {"h001": [1, 0, 1], "h002": [1, 1, 1]})
    s = trial_stats(rows)["sys"]
    assert s["pass_at_1"] == round((2 / 3 + 1) / 2, 4)
    assert s["pass_all"] == 0.5  # only h002 stable-exact
    assert s["flip_rate"] == 0.5


def test_single_trial_never_pass_all():
    rows = _rows("sys", {"h001": [1]})
    s = trial_stats(rows)["sys"]
    assert s["pass_all"] == 0.0  # len<2 trials can't establish stability
    assert s["flip_rate"] == 0.0
