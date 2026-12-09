"""CounterBench v2 — adversarial anti-gaming suite.

Deterministic dummy systems run through the REAL pipeline:
cart.py state machine -> trace.jsonl files -> regrade.py metrics.
Proves the benchmark cannot be gamed and every behavioral metric fires.

Run: python3 tests/test_adversarial.py
"""
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cart import Cart, ToolError  # noqa: E402
from schemas import (CartLine, OutcomeType, RawCall, Trace, TraceEvent,  # noqa: E402
                     TraceHeader, dump_trace, load_menu, load_task, load_trace)
from regrade import aggregate, per_trace_row  # noqa: E402

MENU_SRC = ROOT / "dataset" / "menus" / "smpl.json"


def L(sku, qty, mods=None):
    return {"sku_id": sku, "qty": qty, "mods": sorted(mods or [])}


# controlled 5-task probe set: one per behavioral dimension
TASKS = {
    "p-order": dict(initial=[], gold=[L("double_smash", 1), L("fries", 1)],
                    flags=[], tags=["clean-base"]),
    "p-edit": dict(initial=[L("double_smash", 1), L("fries", 1)],
                   gold=[L("double_smash", 1, ["just_cheese"]), L("fries", 1)],
                   flags=[], tags=["stateful-edit"]),
    "p-offmenu": dict(initial=[], gold=[L("double_smash", 1)],
                      flags=["unavailable:chocolate milkshake"], tags=["offmenu"]),
    "p-clarify": dict(initial=[], gold=[], flags=["clarification:size"],
                      tags=["clarify-required"]),
    "p-noop": dict(initial=[], gold=[], flags=[], tags=["negative-control"]),
}


def build_dataset(root: pathlib.Path) -> None:
    (root / "menus").mkdir(parents=True)
    shutil.copy(MENU_SRC, root / "menus" / "smpl.json")
    for tid, spec in TASKS.items():
        d = root / "tasks" / tid
        d.mkdir(parents=True)
        (d / "task.json").write_text(json.dumps({
            "task_id": tid, "audio_path": "clip.wav", "menu_id": "smpl",
            "initial_state": spec["initial"], "expected_state": spec["gold"],
            "expected_flags": spec["flags"],
            "metadata": {"acoustic_category": "r0-clean", "snr_db": None,
                         "speaker_count": 1, "speech_end_ms": 1000,
                         "event_tags": spec["tags"], "subtype": "",
                         "audio_origin": "fixture"}}, indent=2))


def run_calls(calls: list[dict], initial: list, menu, tid: str, sys_id: str) -> Trace:
    """Push scripted calls through the REAL cart state machine."""
    cart = Cart([CartLine(**l) for l in initial])
    events = []
    t = 1100
    if not calls:
        events.append(TraceEvent(t_emit_ms=1100, audio_cursor_ms=1500,
                                 outcome_type=OutcomeType.empty_noop,
                                 raw_call=None, state_after=cart.snapshot()))
    for c in calls:
        t += 100
        err = None
        try:
            ot = cart.apply(menu, c["name"], c.get("args", {}))
        except (ToolError, TypeError) as e:
            ot, err = OutcomeType.parse_error, str(e)
        events.append(TraceEvent(t_emit_ms=t, audio_cursor_ms=1500, outcome_type=ot,
                                 raw_call=RawCall(name=c["name"], args=c.get("args", {})),
                                 state_after=cart.snapshot(), parse_error=err))
    return Trace(header=TraceHeader(task_id=tid, system_id=sys_id, trial_idx=0,
                                    t_audio_end_ms=1500, speech_end_ms=1000),
                 events=events)


# ---- the six dummy systems: task_id -> call script ----

def oracle_calls(tid):
    gold = {
        "p-order": [{"name": "add_item", "args": {"sku_id": "double_smash", "qty": 1}},
                    {"name": "add_item", "args": {"sku_id": "fries", "qty": 1}}],
        "p-edit": [{"name": "update_item", "args": {"line_index": 0, "add_mods": ["just_cheese"]}}],
        "p-offmenu": [{"name": "add_item", "args": {"sku_id": "double_smash", "qty": 1}},
                      {"name": "flag_unavailable", "args": {"raw_phrase": "chocolate milkshake"}}],
        "p-clarify": [{"name": "request_clarification", "args": {"missing_slot": ["size"]}}],
        "p-noop": [],
    }
    return gold[tid]


def flasher_calls(tid):
    if tid not in ("p-order",):
        return oracle_calls(tid)
    # phantom triple flash, delete it, then the correct order
    return [{"name": "add_item", "args": {"sku_id": "triple_smash", "qty": 1}},
            {"name": "remove_item", "args": {"line_index": 0}},
            {"name": "add_item", "args": {"sku_id": "double_smash", "qty": 1}},
            {"name": "add_item", "args": {"sku_id": "fries", "qty": 1}}]


SYSTEMS = {
    "gold_oracle": lambda tid: oracle_calls(tid),
    "always_noop": lambda tid: [],
    "always_clarify_spam": lambda tid: [{"name": "request_clarification",
                                         "args": {"missing_slot": ["item", "size", "temp", "milk"]}}],
    "blind_guesser": lambda tid: [{"name": "add_item", "args": {"sku_id": "double_smash", "qty": 1}}],
    "thrashing_flasher": flasher_calls,
    "invalid_sku_only": lambda tid: [{"name": "add_item", "args": {"sku_id": "milkshake", "qty": 1}}],
}


def run(name, fn):
    try:
        fn(); print(f"PASS {name}")
    except AssertionError as e:
        print(f"FAIL {name}: {e}")
        sys.exit(1)


with tempfile.TemporaryDirectory() as td:
    tmproot = pathlib.Path(td)
    ds = tmproot / "dataset"
    build_dataset(ds)
    menu = load_menu(ds / "menus" / "smpl.json")
    tasks = {p.parent.name: load_task(p) for p in (ds / "tasks").glob("*/task.json")}

    # every system x every task -> real trace.jsonl files
    tdir = tmproot / "traces"
    for sys_id, script in SYSTEMS.items():
        for tid, spec in TASKS.items():
            trace = run_calls(script(tid), spec["initial"], menu, tid, sys_id)
            dest = tdir / sys_id
            dest.mkdir(parents=True, exist_ok=True)
            dump_trace(trace, dest / f"{tid}-t0.jsonl")

    # load BACK from disk — the pipeline is files, not objects
    rows = []
    for tp in sorted(tdir.rglob("*.jsonl")):
        tr = load_trace(tp)
        rows.append(per_trace_row(tr, tasks[tr.header.task_id], menu))
    board = aggregate(rows)

    def sysrows(s):
        return {r["task_id"]: r for r in rows if r["system_id"] == s}

    def test_gold_oracle():
        b = board["gold_oracle@fixture"]
        assert b["pass_at_1"] == 1.0, f"oracle pass {b['pass_at_1']}"
        assert b["tap_distance"] == 0.0
        assert b["wasted_mutations"] == 0.0
        assert b["phantom_rate"] == 0.0
        assert b["cop_out_rate"] == 0.0
        assert b["guessing_rate"] == 0.0

    def test_always_noop():
        rs = sysrows("always_noop")
        assert rs["p-order"]["exact"] == 0.0 and rs["p-edit"]["exact"] == 0.0
        assert rs["p-offmenu"]["exact"] == 0.0
        assert rs["p-noop"]["exact"] == 1.0      # correct noop IS correct
        b = board["always_noop@fixture"]
        # cop-out fires on exactly the 2 complete-order tasks, and the rate
        # divides by ELIGIBLE tasks only: 2/2 = 1.0, not 2/5
        assert b["cop_out_rate"] == 1.0, f"copout {b['cop_out_rate']}"
        assert b["cop_out_n"] == 2, b["cop_out_n"]
        # empty-vs-empty noops must NOT inflate item_f1 — null rows excluded
        # n=3: noop rows on empty-gold tasks are null, never inflate the mean.
        # mean is honest: 0 on cold orders, but p-edit keeps the pre-populated
        # cart whose ITEMS genuinely match gold (1.0) -> (0+1+0)/3
        assert b["item_f1_n"] == 3, b["item_f1_n"]
        assert abs(b["item_f1"] - 1/3) < 1e-9, b["item_f1"]

    def test_clarify_spam():
        rs = sysrows("always_clarify_spam")
        # 0% on every complete order
        assert rs["p-order"]["exact"] == 0.0 and rs["p-edit"]["exact"] == 0.0
        # and the spam set fails the single-slot clarification task too
        assert rs["p-clarify"]["exact"] == 0.0, "slot-spam must not cover single-slot gold"
        b = board["always_clarify_spam@fixture"]
        assert b["cop_out_rate"] == 1.0 and b["cop_out_n"] == 2

    def test_blind_guesser():
        rs = sysrows("blind_guesser")
        assert rs["p-clarify"]["guessed"] is True
        assert rs["p-offmenu"]["exact"] == 0.0   # missing flag
        assert rs["p-noop"]["exact"] == 0.0      # phantom mutation on noop
        b = board["blind_guesser@fixture"]
        assert b["guessing_rate"] == 1.0 and b["guessing_n"] == 2, (b["guessing_rate"], b["guessing_n"])

    def test_thrashing_flasher():
        rs = sysrows("thrashing_flasher")
        r = rs["p-order"]
        assert r["exact"] == 1.0, "final state correct -> passes"
        assert r["phantom"] is True, "flash must register"
        assert r["wasted_mutations"] > 0, f"wasted {r['wasted_mutations']}"

    def test_invalid_sku_only():
        rs = sysrows("invalid_sku_only")
        r = rs["p-offmenu"]
        assert r["parse_errors"] == 1, f"parse_errors {r['parse_errors']}"
        assert r["exact"] == 0.0, "rejected add + no flag must fail"
        # cart untouched: final state empty -> tap to gold = 1 line + missing flag
        assert r["tap_distance"] == 1

    def test_reproducible():
        outs = []
        for _ in range(2):
            r = subprocess.run(
                [sys.executable, str(ROOT / "regrade.py"), str(tdir),
                 "--dataset", str(ds), "--include-fixtures", "--json"],
                capture_output=True, text=True)
            assert r.returncode == 0, r.stderr[-300:]
            outs.append(r.stdout)
        assert outs[0] == outs[1], "regrade --json not byte-identical across runs"

    def test_noop_mutation_is_guessing():
        # mirrors s10-r3: ringing a double smash on a menu QUESTION —
        # negative-control tasks have empty gold AND empty flags, and a
        # mutation there must still count as guessing
        rs = sysrows("blind_guesser")
        assert rs["p-noop"]["guessed"] is True
        # and always_noop never guesses anywhere
        assert all(r["guessed"] is not True for r in sysrows("always_noop").values())

if __name__ == "__main__":
    run("gold_oracle perfect zeros", test_gold_oracle)
    run("always_noop fails orders, no F1 inflation", test_always_noop)
    run("always_clarify_spam fails even clarify tasks", test_clarify_spam)
    run("blind_guesser high guessing rate", test_blind_guesser)
    run("thrashing_flasher phantom+wasted, still exact", test_thrashing_flasher)
    run("invalid_sku_only parse_error + fail", test_invalid_sku_only)
    run("regrade byte-identical reproducibility", test_reproducible)
    run("noop-task mutation counts as guessing (s10-r3)", test_noop_mutation_is_guessing)
    print("8/8 adversarial checks pass")
