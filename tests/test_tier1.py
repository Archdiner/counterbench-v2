"""CounterBench v2 — Tier 1: strict exactness, orderable-fill, loop guard.
Proper pytest style. Run: python3 -m pytest tests/test_tier1.py"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cart import MAX_EVENTS_PER_TASK, Cart, bounded_calls  # noqa: E402
from regrade import per_trace_row  # noqa: E402
from schemas import (OutcomeType, RawCall, TaskFixture, TaskMeta, Trace,  # noqa: E402
                     TraceEvent, TraceHeader, load_menu)

MENU = load_menu(ROOT / "dataset" / "menus" / "smpl.json")


def make_task(task_id="t-noop", initial=None, expected=None, flags=None):
    return TaskFixture(
        task_id=task_id, audio_path="clip.wav", menu_id="smpl",
        initial_state=initial or [], expected_state=expected or [],
        expected_flags=flags or [],
        metadata=TaskMeta(speech_end_ms=2000, audio_origin="fixture"))


def make_trace(events, task_id="t-noop"):
    return Trace(
        header=TraceHeader(task_id=task_id, system_id="sys-test", trial_idx=0,
                           t_start_ms=0, t_audio_end_ms=2500, speech_end_ms=2000,
                           stop_reason="completed", usage={}),
        events=events)


def ev(outcome, state, parse_error=None, name="add_item", args=None):
    rc = RawCall(name=name, args=args or {}) if outcome == OutcomeType.state_mutation else None
    return TraceEvent(t_emit_ms=2600, audio_cursor_ms=2500, outcome_type=outcome,
                      raw_call=rc, state_after=state, parse_error=parse_error)


# ---- (a) parse error on an empty-cart gold task: exact_state=1, exact_strict=0 ----

def test_parse_error_on_empty_gold_leaks_raw_exact():
    """The no-op leak: gold expects silence, system emitted nothing actionable
    but DID suffer a cart-level parse rejection. Final state trivially matches
    (empty == empty) — raw exact passes, strict must not."""
    task = make_task()  # empty initial, empty expected, no flags = pure noop control
    tr = make_trace([ev(OutcomeType.parse_error, [], parse_error="unknown sku 'burger'")])
    row = per_trace_row(tr, task, MENU)
    assert row["exact_state"] == 1.0
    assert row["exact_strict"] == 0.0
    assert row["exact"] == 1.0  # legacy field mirrors exact_state
    assert row["parse_errors"] == 1


# ---- (b) valid empty_noop: both exactness flavors pass ----

def test_clean_empty_noop_passes_both():
    task = make_task()
    tr = make_trace([ev(OutcomeType.empty_noop, [])])
    row = per_trace_row(tr, task, MENU)
    assert row["exact_state"] == 1.0
    assert row["exact_strict"] == 1.0
    assert row["parse_errors"] == 0


def test_strict_voids_recovered_runs():
    """Even when the system recovers to the correct final state after a
    parse rejection, strict exactness voids the run."""
    task = make_task(task_id="t-order", expected=[{"sku_id": "fries", "qty": 1, "mods": []}])
    final = [{"sku_id": "fries", "qty": 1, "mods": []}]
    events = [
        ev(OutcomeType.parse_error, [], parse_error="unknown sku 'fry'", name="add_item"),
        ev(OutcomeType.state_mutation, final, name="add_item", args={"sku_id": "fries"}),
    ]
    tr = make_trace(events, task_id="t-order")
    row = per_trace_row(tr, task, MENU)
    assert row["exact_state"] == 1.0   # final state is right — recovery counts raw
    assert row["exact_strict"] == 0.0  # but the rejection voids strict


# ---- (c) max_events circuit breaker ----

def test_bounded_calls_truncates_at_breaker():
    calls = [{"name": "add_item", "args": {"sku_id": "fries"}} for _ in range(240)]
    kept, tripped = bounded_calls(calls)
    assert len(kept) == MAX_EVENTS_PER_TASK == 25
    assert tripped is True


def test_bounded_calls_passes_normal_emissions():
    calls = [{"name": "add_item", "args": {"sku_id": "fries"}} for _ in range(6)]
    kept, tripped = bounded_calls(calls)
    assert kept == calls and tripped is False


def test_runaway_flag_on_historical_style_trace():
    """A trace replaying the gemma4-e2b h072-r1 pathology (240 events on one
    clip) must surface runaway=True and n_events in the regrade row."""
    final_line = {"sku_id": "fries", "qty": 1, "mods": []}
    events = [ev(OutcomeType.state_mutation, [final_line], name="add_item",
                 args={"sku_id": "fries"}) for _ in range(30)]
    tr = make_trace(events, task_id="t-order")
    task = make_task(task_id="t-order", expected=[final_line])
    row = per_trace_row(tr, task, MENU)
    assert row["n_events"] == 30
    assert row["runaway"] is True


def test_normal_trace_not_runaway():
    final_line = {"sku_id": "fries", "qty": 1, "mods": []}
    events = [ev(OutcomeType.state_mutation, [final_line], name="add_item",
                 args={"sku_id": "fries"})]
    tr = make_trace(events, task_id="t-order")
    task = make_task(task_id="t-order", expected=[final_line])
    row = per_trace_row(tr, task, MENU)
    assert row["n_events"] == 1
    assert row["runaway"] is False


def test_breaker_halts_cart_replay_cleanly():
    """End-to-end: applying a truncated runaway emission to the cart leaves
    a valid cart state, not a crash — the guard halts the loop, the trace
    simply ends early."""
    cart = Cart([])
    calls = [{"name": "update_item", "args": {"line_index": 0, "qty_delta": 1}}
             for _ in range(240)]
    calls.insert(0, {"name": "add_item", "args": {"sku_id": "fries"}})
    kept, tripped = bounded_calls(calls)
    applied = 0
    for c in kept:
        try:
            cart.apply(MENU, c["name"], c["args"])
            applied += 1
        except Exception:
            pass  # qty_delta errors etc — irrelevant; we test the halt, not semantics
    assert tripped is True
    assert applied <= MAX_EVENTS_PER_TASK
    assert len(cart.lines) <= 1  # cart is a valid snapshot, not corrupted
