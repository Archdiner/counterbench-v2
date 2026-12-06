"""CounterBench v2 — regrade verification on committed mock traces.
Run: python3 tests/test_regrade.py"""
import sys, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from schemas import load_menu, load_task, load_trace
from regrade import aggregate, compare, per_trace_row

DS = ROOT / "dataset"
TR = ROOT / "tests" / "fixtures" / "traces"

menus = {p.stem: load_menu(p) for p in (DS / "menus").glob("*.json")}
tasks = {p.parent.name: load_task(p) for p in (DS / "tasks").glob("*/task.json")}

rows = []
for tp in sorted(TR.rglob("*.jsonl")):
    tr = load_trace(tp)
    t = tasks[tr.header.task_id]
    rows.append(per_trace_row(tr, t, menus[t.menu_id]))

board = aggregate(rows)

def run(name, fn):
    try:
        fn(); print(f"PASS {name}")
    except AssertionError as e:
        print(f"FAIL {name}: {e}"); sys.exit(1)

def t_board_shape():
    assert set(board) == {"sys-good", "sys-messy"}
    g, m = board["sys-good"], board["sys-messy"]
    assert g["pass_at_1"] == 1.0 and g["pass_all_trials"] == 1.0
    assert m["pass_at_1"] == 0.5 and m["pass_all_trials"] == 0.0

def t_exact_rows():
    good = [r for r in rows if r["system_id"] == "sys-good"]
    assert all(r["exact"] == 1.0 for r in good)
    messy = {(r["task_id"], r["trial_idx"]): r["exact"] for r in rows if r["system_id"] == "sys-messy"}
    assert messy[("t-clear-01", 0)] == 1.0 and messy[("t-clear-01", 1)] == 0.0
    assert messy[("t-offmenu-01", 0)] == 0.0 and messy[("t-offmenu-01", 1)] == 1.0

def t_phantom_and_copout():
    m = {r["task_id"] + str(r["trial_idx"]): r for r in rows if r["system_id"] == "sys-messy"}
    assert m["t-edit-010"]["phantom"] is True     # triple_smash flashed
    assert m["t-edit-011"]["cop_out"] is True     # clarified a complete task
    assert all(r["phantom"] is False for r in rows if r["system_id"] == "sys-good")

def t_latency():
    lats = [r["latency_ms"] for r in rows if r["system_id"] == "sys-good"]
    assert all(l is not None and 0 <= l <= 350 for l in lats)
    assert board["sys-good"]["latency_p50_ms"] == 150.0

def t_parse_errors():
    pe = [r for r in rows if r["system_id"] == "sys-messy" and r["task_id"] == "t-offmenu-01" and r["trial_idx"] == 0]
    assert pe[0]["parse_errors"] == 1

def t_mcnemar():
    c = compare(rows, "sys-good", "sys-messy")
    assert c["a_only"] == 3 and c["b_only"] == 0 and c["discordant"] == 3
    assert abs(c["p"] - 0.25) < 1e-9  # 2*(C(3,0))/8 = .25

def t_ci():
    lo, hi = board["sys-good"]["ci95"]
    assert lo <= 1.0 and hi > 0.99 and lo > 0.5

run("board shape + scores", t_board_shape)
run("per-trial exact flags", t_exact_rows)
run("phantom + cop-out detected", t_phantom_and_copout)
run("post-speech latency", t_latency)
run("parse errors counted", t_parse_errors)
run("McNemar paired", t_mcnemar)
run("Wilson CI sane", t_ci)
print("7/7 regrade checks pass")
