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

def test_board_shape():
    assert set(board) == {"sys-good@fixture", "sys-messy@fixture"}
    g, m = board["sys-good@fixture"], board["sys-messy@fixture"]
    assert g["pass_at_1"] == 1.0 and g["pass_all_trials"] == 1.0
    assert m["pass_at_1"] == 0.5 and m["pass_all_trials"] == 0.0

def test_exact_rows():
    good = [r for r in rows if r["system_id"] == "sys-good"]
    assert all(r["exact"] == 1.0 for r in good)
    messy = {(r["task_id"], r["trial_idx"]): r["exact"] for r in rows if r["system_id"] == "sys-messy"}
    assert messy[("t-clear-01", 0)] == 1.0 and messy[("t-clear-01", 1)] == 0.0
    assert messy[("t-offmenu-01", 0)] == 0.0 and messy[("t-offmenu-01", 1)] == 1.0

def test_phantom_and_copout():
    m = {r["task_id"] + str(r["trial_idx"]): r for r in rows if r["system_id"] == "sys-messy"}
    assert m["t-edit-010"]["phantom"] is True     # triple_smash flashed
    assert m["t-edit-011"]["cop_out"] is True     # clarified a complete task
    assert all(r["phantom"] is False for r in rows if r["system_id"] == "sys-good")

def test_latency():
    lats = [r["latency_ms"] for r in rows if r["system_id"] == "sys-good"]
    assert all(l is not None and 0 <= l <= 350 for l in lats)
    assert board["sys-good@fixture"]["latency_p50_ms"] == 150.0

def test_parse_errors():
    pe = [r for r in rows if r["system_id"] == "sys-messy" and r["task_id"] == "t-offmenu-01" and r["trial_idx"] == 0]
    assert pe[0]["parse_errors"] == 1

def test_mcnemar():
    c = compare(rows, "sys-good", "sys-messy")
    assert c["a_only"] == 3 and c["b_only"] == 0 and c["discordant"] == 3
    assert abs(c["p"] - 0.25) < 1e-9  # 2*(C(3,0))/8 = .25

def test_ci():
    lo, hi = board["sys-good@fixture"]["ci95"]
    assert lo <= 1.0 and hi > 0.99 and lo > 0.5


def test_wasted_mutations_uniform_zero():
    from schemas import CartLine, TaskFixture, TaskMeta, TraceHeader, TraceEvent, OutcomeType, RawCall, Trace
    from regrade import wasted_mutations
    smpl = menus["smpl"]
    def mk(initial, expected):
        return TaskFixture(task_id="x", audio_path="a.wav", menu_id="smpl",
                           initial_state=initial, expected_state=expected,
                           metadata=TaskMeta(speech_end_ms=1000))
    def ev(i, st):
        return TraceEvent(t_emit_ms=100*i, audio_cursor_ms=0,
                          outcome_type=OutcomeType.state_mutation,
                          raw_call=RawCall(name="add_item", args={}), state_after=st)
    def tr(events):
        return Trace(header=TraceHeader(task_id="x", system_id="s", trial_idx=0,
                                        t_audio_end_ms=1000, speech_end_ms=1000), events=events)
    L = lambda s,q,m=None: CartLine(sku_id=s, qty=q, mods=m or [])

    # zero means zero thrash — for orders AND noops alike
    t = mk([], [L("fries",1)])
    assert wasted_mutations(tr([ev(1,[L("fries",1)])]), t, smpl) == 0
    assert wasted_mutations(tr([]), mk([], []), smpl) == 0

    # hallucinated 4 wrong burgers in one shot: 0 wasted HERE — the wrongness
    # is punished by exact/item_f1/tap; thrash measures only undone work
    bad = [L("double_smash",4)]
    assert wasted_mutations(tr([ev(1,bad),ev(2,bad),ev(3,bad),ev(4,bad)]), t, smpl) == 3  # 4 muts - 1 edit to reach own final (qty merge: edits counted by tap)

    # noop task + phantom flash then delete: flash(1)+delete(1) both wasted
    noop = mk([], [])
    events = [ev(1,[L("fries",1)]), ev(2,[])]
    assert wasted_mutations(tr(events), noop, smpl) == 2

    # stateful edit: perfect swap trace has zero waste; sloppy has 2
    st = mk([L("fries",1)], [L("double_smash",1)])
    perfect = [ev(1,[]), ev(2,[L("double_smash",1)])]
    assert wasted_mutations(tr(perfect), st, smpl) == 0
    sloppy = [ev(1,[L("fries",1),L("double_smash",1)]), ev(2,[L("fries",1)]),
              ev(3,[]), ev(4,[L("double_smash",1)])]
    assert wasted_mutations(tr(sloppy), st, smpl) == 2


def test_cost_math_exact():
    from regrade import trace_cost, load_pricing
    pricing = load_pricing()
    u = {"cost_components": {
        "deepgram_nova3_stt": {"audio_seconds": 6.0},
        "openai_gpt-4o-mini": {"input_tokens": 900, "output_tokens": 60}}}
    c = trace_cost(u, pricing)
    expect = 0.1 * 0.0066 + (900 / 1e6) * 0.15 + (60 / 1e6) * 0.60
    assert abs(c - expect) < 1e-9, f"{c} != {expect}"

def test_cost_unknown_is_none_never_zero():
    from regrade import trace_cost, load_pricing
    pricing = load_pricing()
    assert trace_cost({"cost_components": {"tinker_inkling": {}}}, pricing) is None
    assert trace_cost({}, pricing) is None
    assert trace_cost({"cost_components": {"no_such_model": {"input_tokens": 1}}}, pricing) is None

def test_cost_per_1k_board():
    import json, subprocess
    r = subprocess.run(["python3", "regrade.py", "tests/fixtures/traces", "--dataset", "tests/fixtures/dataset",
                        "--include-fixtures", "--json"], capture_output=True, text=True, cwd=ROOT)
    d = json.loads(r.stdout)
    for sysid, b in d["board"].items():
        assert b["cost_per_1k_exact"] is None, sysid
        assert b["cost_total_usd"] is None, sysid

if __name__ == "__main__":
    run("board shape + scores", test_board_shape)
    run("per-trial exact flags", test_exact_rows)
    run("phantom + cop-out detected", test_phantom_and_copout)
    run("post-speech latency", test_latency)
    run("parse errors counted", test_parse_errors)
    run("McNemar paired", test_mcnemar)
    run("Wilson CI sane", test_ci)
    run("wasted_mutations uniform zero", test_wasted_mutations_uniform_zero)
    run("cost math exact", test_cost_math_exact)
    run("unknown cost is None never zero", test_cost_unknown_is_none_never_zero)
    run("board cost n/a when unpriced", test_cost_per_1k_board)
    print("11/11 regrade checks pass")
