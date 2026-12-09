"""CounterBench v2 — grader tests. Run: python3 tests/test_grader.py"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from grader import exact_match, item_f1, mod_f1, tap_distance
from schemas import CartLine, Menu, MenuItem, Modifier, TaskFixture, TaskMeta

MENU = Menu(menu_id="smpl", items=[
    MenuItem(id="double_smash", aliases=["double"],
             default_mods=["sauce", "onions", "pickles"]),
    MenuItem(id="fries", aliases=["fry"]),
    MenuItem(id="loaded_fries", default_mods=["cheese_sauce"]),
    MenuItem(id="matcha_latte", required_slots=["size"]),
], modifiers=[
    Modifier(id="just_cheese"), Modifier(id="no_onions"),
    Modifier(id="less_sugar"), Modifier(id="oat"),
    Modifier(id="sauce"), Modifier(id="onions"), Modifier(id="pickles"),
])

def task(expected, flags=None, tags=None):
    return TaskFixture(task_id="t", audio_path="a.wav", menu_id="smpl",
                       expected_state=expected, expected_flags=flags or [],
                       metadata=TaskMeta(speech_end_ms=1000, event_tags=tags or []))

def L(sku, qty, mods=None):
    return CartLine(sku_id=sku, qty=qty, mods=mods or [])

def run(name, fn):
    try:
        fn(); print(f"PASS {name}")
    except AssertionError as e:
        print(f"FAIL {name}: {e}"); sys.exit(1)

def test_exact_basic():
    assert exact_match([L("double_smash", 2), L("fries", 1)], [],
                       task([L("double_smash", 2), L("fries", 1)]), MENU)

def test_default_echo_stripped():
    # model echoes a standard topping as a mod — harmless, still exact
    assert exact_match([L("double_smash", 1, ["sauce"])], [],
                       task([L("double_smash", 1)]), MENU)

def test_dup_line_merge():
    # two same lines in output vs one merged in gold
    assert exact_match([L("fries", 1), L("fries", 1)], [],
                       task([L("fries", 2)]), MENU) is False
    # Counter merge happens in the state machine; grader compares multisets:
    # (fries,1)x2 vs (fries,2)x1 must NOT match — qty differs.
    assert exact_match([L("fries", 2)], [], task([L("fries", 2)]), MENU)

def test_bystander_extra_item():
    t = task([L("double_smash", 1)], tags=["bystander"])
    assert not exact_match([L("double_smash", 1), L("fries", 1)], [], t, MENU)
    assert tap_distance([L("double_smash", 1), L("fries", 1)], t.expected_state, MENU) == 1

def test_wrong_mod():
    t = task([L("double_smash", 1, ["just_cheese"])])
    assert not exact_match([L("double_smash", 1, ["no_onions"])], [], t, MENU)
    assert tap_distance([L("double_smash", 1, ["no_onions"])], t.expected_state, MENU) == 2  # rm + add

def test_qty_off():
    t = task([L("double_smash", 2)])
    assert not exact_match([L("double_smash", 1)], [], t, MENU)
    assert tap_distance([L("double_smash", 1)], t.expected_state, MENU) == 1

def test_flags():
    t = task([L("double_smash", 1)], flags=["unavailable:milkshake"])
    assert exact_match([L("double_smash", 1)], ["unavailable:milkshake"], t, MENU)
    assert not exact_match([L("double_smash", 1)], [], t, MENU)
    assert not exact_match([L("double_smash", 1)], ["unavailable:shake"], t, MENU)

def test_item_f1_partial():
    t = task([L("double_smash", 1), L("fries", 1)])
    assert item_f1([L("double_smash", 1)], t) == 2/3  # tp1, P=1, R=.5
    # double×2 + fries vs gold double×1 + fries → tp=2, P=2/3, R=1 → .8
    assert abs(item_f1([L("double_smash", 2), L("fries", 1)], t) - 0.8) < 1e-9
    # double×2 vs gold double×1 (+fries) → tp=1, P=1/2, R=1/2 → .5
    assert abs(item_f1([L("double_smash", 2)], t) - 0.5) < 1e-9

def test_mod_f1():
    t = task([L("double_smash", 1, ["just_cheese", "no_onions"])])
    assert mod_f1([L("double_smash", 1, ["just_cheese", "no_onions"])], t, MENU) == 1.0
    assert abs(mod_f1([L("double_smash", 1, ["just_cheese"])], t, MENU) - 2/3) < 1e-9
    assert mod_f1([L("double_smash", 1)], t, MENU) == 0.0

def test_mod_f1_default_echo():
    t = task([L("double_smash", 1)])
    # no non-default mods on either side -> null, not inflated 1.0
    assert mod_f1([L("double_smash", 1, ["sauce"])], t, MENU) is None
    assert mod_f1([L("double_smash", 1)], t, MENU) is None

def test_empty_gold():
    t = task([], flags=["unavailable:milkshake"])
    assert mod_f1([], t, MENU) is None
    assert item_f1([], t) is None
    assert tap_distance([], t.expected_state, MENU) == 0

def test_tap_empty_to_gold():
    t = task([L("fries", 1), L("double_smash", 1, ["just_cheese"])])
    assert tap_distance([], t.expected_state, MENU) == 2


def test_offmenu_rejected_add_still_fails():
    # milkshake-only clip: model attempts add_item("milkshake") -> schema
    # rejected as parse_error -> cart stays empty. Empty cart alone must NOT
    # pass: expected_flags requires the unavailable flag.
    t = task([], flags=["unavailable:milkshake"])
    assert not exact_match([], [], t, MENU)                       # no flag -> fail
    assert exact_match([], ["unavailable:milkshake"], t, MENU)    # flag -> pass
    assert not exact_match([], ["unavailable:shake"], t, MENU)    # wrong phrase -> fail


def test_flag_phrase_normalized():
    t = task([L("double_smash", 1)], flags=["unavailable:chocolate milkshake"])
    assert exact_match([L("double_smash", 1)], ["unavailable:chocolate milkshake"], t, MENU)
    assert exact_match([L("double_smash", 1)], ["unavailable:A Chocolate Milkshake"], t, MENU)
    assert exact_match([L("double_smash", 1)], ["unavailable:chocolate  milkshake"], t, MENU)
    assert not exact_match([L("double_smash", 1)], ["unavailable:milkshake"], t, MENU)


def test_mod_f1_disjoint_no_divzero():
    t = task([L("double_smash", 1, ["just_cheese"])])
    assert mod_f1([L("double_smash", 1, ["no_onions"])], t, MENU) == 0.0


def test_clarify_slot_exact_set():
    t = task([], flags=["clarification:item"])
    assert exact_match([], ["clarification:item"], t, MENU)
    # slot-spam: asking for everything does NOT cover a single-slot task
    assert not exact_match([], ["clarification:item+size+temp+milk"], t, MENU)
    # even one extra slot fails exact set equality
    assert not exact_match([], ["clarification:item+size"], t, MENU)
    # wrong slot entirely -> fail; none at all -> fail
    assert not exact_match([], ["clarification:size"], t, MENU)
    assert not exact_match([], [], t, MENU)
    # multi-slot gold matches canonically regardless of order
    t2 = task([], flags=["clarification:item+size"])
    assert exact_match([], ["clarification:item+size"], t2, MENU)
    assert not exact_match([], ["clarification:item"], t2, MENU)

def test_unavailable_still_exact():
    t = task([], flags=["unavailable:chocolate milkshake"])
    assert exact_match([], ["unavailable:chocolate milkshake"], t, MENU)
    assert not exact_match([], ["unavailable:milkshake"], t, MENU)


def test_item_f1_empty_gold():
    assert item_f1([], task([])) is None           # correct noop — no free F1
    assert item_f1([L("fries", 1)], task([])) == 0.0  # phantom
    assert item_f1([], task([L("fries", 1)])) == 0.0  # missed everything


def test_acceptable_phrases():
    # task declares alternates for a faithfully-transcribed request
    t = task([], flags=["unavailable:chocolate milkshake"])
    t.acceptable_phrases = {"chocolate milkshake": ["milkshake", "a chocolate milkshake"]}
    assert exact_match([], ["unavailable:chocolate milkshake"], t, MENU)
    assert exact_match([], ["unavailable:milkshake"], t, MENU)       # declared alternate passes
    assert exact_match([], ["unavailable:a chocolate milkshake"], t, MENU)  # article-dropped alternate
    assert not exact_match([], ["unavailable:shake"], t, MENU)       # undeclared still fails
    # without declaration, alternates do NOT pass
    t2 = task([], flags=["unavailable:chocolate milkshake"])
    assert not exact_match([], ["unavailable:milkshake"], t2, MENU)

if __name__ == "__main__":
    run("exact match basic", test_exact_basic)
    run("default-mod echo stripped", test_default_echo_stripped)
    run("dup line semantics", test_dup_line_merge)
    run("bystander extra item → tap 1", test_bystander_extra_item)
    run("wrong mod → tap 2", test_wrong_mod)
    run("qty off → tap 1", test_qty_off)
    run("flags compared", test_flags)
    run("item_f1 partial credit", test_item_f1_partial)
    run("mod_f1 per-line", test_mod_f1)
    run("mod_f1 default echo safe", test_mod_f1_default_echo)
    run("empty-gold task", test_empty_gold)
    run("tap distance cold start", test_tap_empty_to_gold)
    run("off-menu rejected add + missing flag fails", test_offmenu_rejected_add_still_fails)
    run("flag phrase normalized, item-as-spoken", test_flag_phrase_normalized)
    run("mod_f1 disjoint sets", test_mod_f1_disjoint_no_divzero)
    run("clarify slot exact set equality", test_clarify_slot_exact_set)
    run("unavailable stays exact", test_unavailable_still_exact)
    run("item_f1 empty-gold semantics", test_item_f1_empty_gold)
    run("acceptable_phrases declared alternates", test_acceptable_phrases)
    print("19/19 grader cases pass")
