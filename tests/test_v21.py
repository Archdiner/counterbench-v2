"""counterbench v2.1 contract tests. Run: python3 tests/test_v21.py"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from contract_v21 import CartV21, tool_schemas_v21, MAX_EVENTS
from cart import ToolError
from schemas import Menu, MenuItem

MENU = Menu(menu_id="t", items=[MenuItem(id="x", aliases=[])])

def expect_err(fn, label):
    try:
        fn()
    except ToolError:
        print("PASS", label)
        return
    raise AssertionError(f"FAIL {label}: no ToolError")


def test_v21_contract_split():
    c = CartV21()
    c.add_item(MENU, "x", 2)
    c.set_item_qty(MENU, 0, 3)
    assert c.lines[0].qty == 3, "set_item_qty absolute"
    print("PASS set_item_qty absolute")
    c.change_item_qty(MENU, 0, -1)
    assert c.lines[0].qty == 2, "change_item_qty relative"
    print("PASS change_item_qty relative")
    expect_err(lambda: c.update_item(MENU, 0, qty=5), "update_item rejects qty")
    expect_err(lambda: c.update_item(MENU, 0, qty_delta=1), "update_item rejects qty_delta")
    expect_err(lambda: c.change_item_qty(MENU, 0, -2), "drop below 1 rejected")

    c2 = CartV21()
    c2.add_item(MENU, "x", 1)
    def loop():
        for _ in range(MAX_EVENTS + 5):
            c2.change_item_qty(MENU, 0, 1)
    expect_err(loop, f"loop guard fires at {MAX_EVENTS}")

    names = [t["function"]["name"] for t in tool_schemas_v21()]
    assert names == ["add_item", "update_item", "set_item_qty", "change_item_qty",
                     "remove_item", "request_clarification", "flag_unavailable"], names
    print("PASS schema surface:", names)
    print("all v2.1 contract tests pass")
