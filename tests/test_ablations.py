"""CounterBench v2 — Tier 2 ablation contract tests. pytest-native."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402

from ablations.contracts import (CONTRACTS, CartQtyTools, CartSplit,  # noqa: E402
                                 schemas_qty_tools, schemas_split_tool)
from cart import Cart, ToolError  # noqa: E402
from schemas import OutcomeType, load_menu  # noqa: E402

MENU = load_menu(ROOT / "dataset" / "menus" / "smpl.json")


# ---------- split_line ----------

def test_split_line_basic():
    c = CartSplit([])
    c.add_item(MENU, "double_smash", 2)
    c.split_line(MENU, 0, 1, add_mods=["no_onions"])
    assert len(c.lines) == 2
    assert c.lines[0].qty == 1 and c.lines[0].mods == []
    assert c.lines[1].qty == 1 and c.lines[1].mods == ["no_onions"]


def test_split_line_inserted_adjacent():
    """New line lands directly after the source line — row order is legible."""
    c = CartSplit([])
    c.add_item(MENU, "double_smash", 2)
    c.add_item(MENU, "fries", 1)
    c.split_line(MENU, 0, 1, add_mods=["no_onions"])
    assert [l.sku_id for l in c.lines] == ["double_smash", "double_smash", "fries"]


def test_split_line_remove_mods():
    c = CartSplit([])
    c.add_item(MENU, "double_smash", 3, mods=["no_onions"])
    c.split_line(MENU, 0, 2, remove_mods=["no_onions"])
    assert c.lines[0].qty == 1 and c.lines[0].mods == ["no_onions"]
    assert c.lines[1].qty == 2 and c.lines[1].mods == []


def test_split_line_rejects_splitting_everything():
    c = CartSplit([])
    c.add_item(MENU, "double_smash", 2)
    with pytest.raises(ToolError, match="split_qty"):
        c.split_line(MENU, 0, 2, add_mods=["no_onions"])
    with pytest.raises(ToolError):
        c.split_line(MENU, 0, 0)
    with pytest.raises(ToolError):
        c.split_line(MENU, 0, -1)


def test_split_line_merges_identical_existing_line():
    """Same rule as add_item: identical (sku, mods) lines merge."""
    c = CartSplit([])
    c.add_item(MENU, "double_smash", 2)
    c.add_item(MENU, "double_smash", 1, mods=["no_onions"])
    c.split_line(MENU, 0, 1, add_mods=["no_onions"])
    lines = [(l.qty, l.mods) for l in c.lines]
    assert (2, ["no_onions"]) in lines
    assert sum(l.qty for l in c.lines) == 3


def test_split_line_incompatible_mods_rejected():
    c = CartSplit([])
    c.add_item(MENU, "double_smash", 2)
    # smpl incompatible pairs — check one exists; use menu truth
    conflict_pair = MENU.incompatible_conflict(["no_onions"])
    if conflict_pair is None:
        # find any real pair from the menu and use it
        pairs = MENU.incompatible_modifiers
        pytest.skip("no incompatible pairs in smpl") if not pairs else None
    # apply a conflict pair through split
    pair = MENU.incompatible_modifiers[0] if MENU.incompatible_modifiers else None
    if pair:
        with pytest.raises(ToolError, match="incompatible"):
            c.split_line(MENU, 0, 1, add_mods=list(pair))


def test_split_line_via_apply():
    c = CartSplit([])
    c.add_item(MENU, "double_smash", 2)
    ot = c.apply(MENU, "split_line", {"line_index": 0, "split_qty": 1, "add_mods": ["no_onions"]})
    assert ot == OutcomeType.state_mutation
    assert len(c.lines) == 2


def test_split_line_schema_present():
    names = [t["function"]["name"] for t in schemas_split_tool()]
    assert "split_line" in names
    assert len(names) == 6  # v2 five + split_line
    sp = [t for t in schemas_split_tool() if t["function"]["name"] == "split_line"][0]
    assert sp["function"]["parameters"]["required"] == ["line_index", "split_qty"]


# ---------- qty tools ----------

def test_set_item_qty_absolute():
    c = CartQtyTools([])
    c.add_item(MENU, "fries", 1)
    c.set_item_qty(MENU, 0, 3)
    assert c.lines[0].qty == 3


def test_adjust_item_qty_relative():
    c = CartQtyTools([])
    c.add_item(MENU, "fries", 2)
    c.adjust_item_qty(MENU, 0, 2)
    assert c.lines[0].qty == 4
    c.adjust_item_qty(MENU, 0, -1)
    assert c.lines[0].qty == 3


def test_adjust_below_one_rejected():
    c = CartQtyTools([])
    c.add_item(MENU, "fries", 1)
    with pytest.raises(ToolError):
        c.adjust_item_qty(MENU, 0, -1)


def test_update_item_modifier_only():
    """The mutual-exclusion error class is gone: qty fields on update_item
    are rejected with a pointer to the right tool, and mod edits still work."""
    c = CartQtyTools([])
    c.add_item(MENU, "double_smash", 1)
    with pytest.raises(ToolError, match="set_item_qty"):
        c.update_item(MENU, 0, qty=2)
    with pytest.raises(ToolError, match="adjust_item_qty"):
        c.update_item(MENU, 0, qty_delta=1)
    # zero-delta tolerance preserved (structured-output models emit it)
    c.update_item(MENU, 0, qty_delta=0, add_mods=["no_onions"])
    assert c.lines[0].mods == ["no_onions"]


def test_qty_tools_via_apply():
    c = CartQtyTools([])
    c.add_item(MENU, "fries", 1)
    assert c.apply(MENU, "set_item_qty", {"line_index": 0, "qty": 2}) == OutcomeType.state_mutation
    assert c.apply(MENU, "adjust_item_qty", {"line_index": 0, "qty_delta": 1}) == OutcomeType.state_mutation
    assert c.lines[0].qty == 3
    with pytest.raises(ToolError):
        c.apply(MENU, "update_item", {"line_index": 0, "qty": 5})


def test_qty_schema_shape():
    names = [t["function"]["name"] for t in schemas_qty_tools()]
    assert "set_item_qty" in names and "adjust_item_qty" in names
    upd = [t for t in schemas_qty_tools() if t["function"]["name"] == "update_item"][0]
    props = upd["function"]["parameters"]["properties"]
    assert "qty" not in props and "qty_delta" not in props
    assert "add_mods" in props and "remove_mods" in props
    assert len(names) == 7  # v2 five + 2 qty tools


# ---------- C0 backward compatibility ----------

def test_c0_contract_is_frozen_v2():
    """The baseline contract must reproduce the frozen v2 schema byte-for-byte
    and use the plain Cart — ablation traces are only comparable if C0 is
    bit-identical to what the published board was swept under."""
    from adapters.inkling_batch import tool_schemas
    c0 = CONTRACTS["C0"]
    assert c0.schemas() == tool_schemas()
    assert type(c0.cart([])) is Cart
    assert c0.transform_prompt("base") == "base"


def test_v2_rowsplit_gold_reachable_via_split_line():
    """h012-style gold (2x -> 1 plain + 1 no_sauce) is reachable in two
    contract operations — the decomposition must produce grading-identical
    state to the manual update+add sequence."""
    from grader import normalize
    manual = Cart([])
    manual.add_item(MENU, "loaded_fries", 2)
    manual.update_item(MENU, 0, qty=1)
    manual.add_item(MENU, "loaded_fries", 1, mods=["no_sauce"])
    split = CartSplit([])
    split.add_item(MENU, "loaded_fries", 2)
    split.split_line(MENU, 0, 1, add_mods=["no_sauce"])
    assert normalize(split.lines, MENU) == normalize(manual.lines, MENU)
