"""CounterBench v2 — cart state machine tests. Run: python3 tests/test_cart.py"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from cart import Cart, ToolError
from schemas import CartLine, Menu, MenuItem, Modifier, OutcomeType

MENU = Menu(menu_id="smpl", items=[
    MenuItem(id="double_smash", aliases=["double", "double burger"],
             default_mods=["sauce", "onions", "pickles"]),
    MenuItem(id="fries", aliases=["fry"]),
    MenuItem(id="loaded_fries", aliases=["loaded fry"], default_mods=["cheese_sauce"]),
], modifiers=[
    Modifier(id="just_cheese", aliases=["plain", "only cheese"]),
    Modifier(id="no_onions", aliases=["without onions", "hold the onions"]),
    Modifier(id="less_ice", aliases=["light ice"]),
    Modifier(id="oat", aliases=["oat milk"]),
])

def run(name, fn):
    try:
        fn()
        print(f"PASS {name}")
    except AssertionError as e:
        print(f"FAIL {name}: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"FAIL {name}: raised {type(e).__name__}: {e}")
        sys.exit(1)

def test_add_merge():
    c = Cart()
    c.add_item(MENU, "double_smash", 1, ["no_onions"])
    c.add_item(MENU, "double_smash", 2, ["no_onions"])
    assert len(c.lines) == 1 and c.lines[0].qty == 3

def test_add_distinct_mods():
    c = Cart()
    c.add_item(MENU, "double_smash", 1, ["just_cheese"])
    c.add_item(MENU, "double_smash", 1, [])
    assert len(c.lines) == 2

def test_alias_sku_and_mod():
    c = Cart()
    c.add_item(MENU, "Double Burger", 1, ["hold the onions"])
    assert c.lines[0].sku_id == "double_smash" and c.lines[0].mods == ["no_onions"]

def test_unknown_sku():
    c = Cart()
    try:
        c.add_item(MENU, "single_smash", 1, [])
    except ToolError as e:
        assert "unknown sku" in str(e)
        return
    raise AssertionError("off-menu add did not raise")

def test_unknown_mod():
    try:
        Cart().add_item(MENU, "fries", 1, ["ketchup_volcano"])
    except ToolError:
        return
    raise AssertionError("unknown mod did not raise")

def test_update():
    c = Cart()
    c.add_item(MENU, "double_smash", 1, ["no_onions"])
    c.update_item(MENU, 0, qty=2, add_mods=["just_cheese"], remove_mods=["no_onions"])
    ln = c.lines[0]
    assert ln.qty == 2 and ln.mods == ["just_cheese"]

def test_update_bad_index():
    c = Cart()
    try:
        c.update_item(MENU, 3, qty=1)
    except ToolError:
        return
    raise AssertionError("out-of-range update did not raise")

def test_remove():
    c = Cart()
    c.add_item(MENU, "fries", 1, [])
    c.add_item(MENU, "double_smash", 1, [])
    c.remove_item(0)
    assert len(c.lines) == 1 and c.lines[0].sku_id == "double_smash"

def test_apply_outcomes():
    c = Cart()
    assert c.apply(MENU, "add_item", {"sku_id": "fries", "qty": 1}) == OutcomeType.state_mutation
    assert c.apply(MENU, "request_clarification", {"missing_slot": "size"}) == OutcomeType.clarification
    assert c.apply(MENU, "flag_unavailable", {"raw_phrase": "milkshake"}) == OutcomeType.unavailable
    try:
        c.apply(MENU, "delete_everything", {})
    except ToolError:
        pass
    else:
        raise AssertionError("unknown tool did not raise")

def test_initial_state():
    c = Cart([CartLine(sku_id="fries", qty=1, mods=[])])
    assert len(c.lines) == 1 and c.lines[0].qty == 1

def test_clarify_args():
    c = Cart()
    try:
        c.apply(MENU, "request_clarification", {})
    except ToolError:
        return
    raise AssertionError("clarify without slot did not raise")

if __name__ == "__main__":
    run("add merges duplicate lines", test_add_merge)
    run("distinct mods stay separate", test_add_distinct_mods)
    run("aliases normalize to canonical", test_alias_sku_and_mod)
    run("off-menu sku rejected", test_unknown_sku)
    run("unknown modifier rejected", test_unknown_mod)
    run("update qty + mods", test_update)
    run("update out-of-range rejected", test_update_bad_index)
    run("remove line", test_remove)
    run("apply() outcome types", test_apply_outcomes)
    run("initial_state honored", test_initial_state)
    run("clarify requires slot", test_clarify_args)
    print("11/11 cart cases pass")
