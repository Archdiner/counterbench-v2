"""CounterBench v2 — Tier 2 ablation contracts. Additive, non-destructive.

Each contract bundles the three things an ablation varies:
  schemas()       tool schema list exposed to the model
  cart(initial)   cart class executing those tools
  prompt_mut()    prompt text transform (suffix/rewrite) matching the schema

C0 baseline is the frozen v2 contract — these never touch it; they subclass.
"""
from __future__ import annotations

from typing import Any

from cart import Cart, ToolError
from adapters.inkling_batch import tool_schemas


# ---------- exp2 C2: split_line ----------

class CartSplit(Cart):
    """v2 contract + first-class row decomposition. split_line moves
    split_qty units off a multi-qty line onto a NEW line with modified
    mods; the remainder stays unmodified on the original line."""

    def split_line(self, menu, line_index: Any, split_qty: Any,
                   add_mods: Any = None, remove_mods: Any = None) -> None:
        i = self._idx(line_index)
        ln = self.lines[i]
        if not isinstance(split_qty, int) or isinstance(split_qty, bool) or split_qty < 1:
            raise ToolError(f"split_qty must be a positive int, got {split_qty!r}")
        if split_qty >= ln.qty:
            raise ToolError(
                f"split_qty {split_qty} >= line qty {ln.qty} — splitting everything "
                f"off is update_item/remove_item's job, not split_line")
        adds = self._norm_mods(menu, add_mods)
        rms = self._norm_mods(menu, remove_mods)
        new_mods = sorted((set(ln.mods) | set(adds)) - set(rms))
        self._check_compat(menu, new_mods)
        ln.qty -= split_qty
        # merge into an existing identical line if one exists (same rule as add_item)
        from schemas import CartLine
        for other in self.lines:
            if other is not ln and other.sku_id == ln.sku_id and other.mods == new_mods:
                other.qty += split_qty
                return
        self.lines.insert(i + 1, CartLine(sku_id=ln.sku_id, qty=split_qty, mods=new_mods))

    def apply(self, menu, name, args):
        if name == "split_line":
            from schemas import OutcomeType
            self.split_line(menu, **args)
            return OutcomeType.state_mutation
        return super().apply(menu, name, args)


def schemas_split_tool() -> list[dict]:
    """v2 schemas + split_line."""
    base = tool_schemas()
    mods = {"type": "array", "items": {"type": "string"}, "description": "non-default modifier ids"}
    split = {"type": "function", "function": {
        "name": "split_line",
        "description": "Split units off a multi-qty cart line onto a NEW line with different "
                       "modifiers — 'two burgers, one with no onions': split_line the customized "
                       "units, remainder stays unmodified on the original line",
        "parameters": {"type": "object", "properties": {
            "line_index": {"type": "integer", "description": "0-based cart line index"},
            "split_qty": {"type": "integer", "minimum": 1,
                          "description": "how many units move to the new line"},
            "add_mods": mods, "remove_mods": mods},
            "required": ["line_index", "split_qty"]}}}
    return base[:2] + [split] + base[2:]


SPLIT_TOOL_PROMPT = """

SPLIT_TOOL: you have a first-class split_line(line_index, split_qty,
add_mods, remove_mods) tool. When a customer customizes units of a
multi-qty line differently, prefer split_line over manual decrement+add:
it moves split_qty units onto a new line with the mod changes applied,
leaving the rest of the line untouched."""


# ---------- exp2 C1: one-shot worked example ----------

# canonical example — same one validated in the Tier 1 ablation (8%->58%)
ROW_SPLIT_ONESHOT = """

WORKED EXAMPLE — splitting a row (follow this pattern exactly):
The cart already contains [{"sku_id": "double_smash", "qty": 2, "mods": []}]
and the customer says: "actually, one of those with no onions."
Correct emission, two calls:
  update_item(line_index 0, qty 1)                       <- untargeted unit stays
  add_item(double_smash, qty 1, mods ["no_onions"])      <- customized unit gets its OWN line
WRONG: putting no_onions on the original line, or reducing the quantity
without creating the second line. Whenever units of a multi-qty line are
customized differently, the customized units ALWAYS move to their own new
line via add_item, and the original line shrinks to the untargeted count.
"""


# ---------- exp3: explicit qty tools ----------

class CartQtyTools(Cart):
    """update_item loses qty/qty_delta entirely — modifier edits only.
    Quantities move to two explicit tools so the absolute-vs-relative
    decision is structural, not a mutually-exclusive-field puzzle."""

    def update_item(self, menu, line_index, qty=None, qty_delta=None,
                    add_mods=None, remove_mods=None):
        if qty is not None or qty_delta not in (None, 0):
            raise ToolError("update_item is modifier-only — use set_item_qty "
                            "(absolute) or adjust_item_qty (relative)")
        return super().update_item(menu, line_index, qty=None, qty_delta=None,
                                   add_mods=add_mods, remove_mods=remove_mods)

    def set_item_qty(self, menu, line_index, qty):
        """absolute: 'make it 2' -> qty=2."""
        return super().update_item(menu, line_index, qty=qty)

    def adjust_item_qty(self, menu, line_index, qty_delta):
        """relative: 'add 2 more' -> +2, 'drop one' -> -1."""
        return super().update_item(menu, line_index, qty_delta=qty_delta)

    def apply(self, menu, name, args):
        from schemas import OutcomeType
        if name == "set_item_qty":
            self.set_item_qty(menu, **args)
            return OutcomeType.state_mutation
        if name == "adjust_item_qty":
            self.adjust_item_qty(menu, **args)
            return OutcomeType.state_mutation
        return super().apply(menu, name, args)


def schemas_qty_tools() -> list[dict]:
    """v2 schemas with update_item qty fields removed; two explicit qty tools."""
    base = tool_schemas()
    out = []
    for t in base:
        if t["function"]["name"] == "update_item":
            t = {"type": "function", "function": {
                "name": "update_item",
                "description": "Edit modifiers on an existing cart line (0-based line_index). "
                               "Modifier edits only — use set_item_qty/adjust_item_qty for quantities",
                "parameters": {"type": "object", "properties": {
                    "line_index": {"type": "integer"},
                    "add_mods": {"type": "array", "items": {"type": "string"}},
                    "remove_mods": {"type": "array", "items": {"type": "string"}}},
                    "required": ["line_index"]}}}
        out.append(t)
    idx = {"type": "integer", "description": "0-based cart line index"}
    setq = {"type": "function", "function": {
        "name": "set_item_qty",
        "description": "Set a cart line's absolute final quantity — 'make it 2', 'I want 3 total' -> qty",
        "parameters": {"type": "object", "properties": {
            "line_index": idx, "qty": {"type": "integer", "minimum": 1}},
            "required": ["line_index", "qty"]}}}
    adj = {"type": "function", "function": {
        "name": "adjust_item_qty",
        "description": "Change a cart line's quantity relatively — 'add 2 more' -> qty_delta=+2, 'drop one' -> qty_delta=-1",
        "parameters": {"type": "object", "properties": {
            "line_index": idx, "qty_delta": {"type": "integer"}},
            "required": ["line_index", "qty_delta"]}}}
    return out[:2] + [setq, adj] + out[2:]


QTY_TOOLS_PROMPT = """

QUANTITY TOOLS (replaces the qty/qty_delta rule): quantities have their own
tools — never pass qty fields to update_item.
  totals phrasing is ABSOLUTE — 'make it 2', 'I want 3 total' -> set_item_qty(line_index, qty)
  additive/subtractive phrasing is RELATIVE — 'add 2 more', 'drop one' -> adjust_item_qty(line_index, qty_delta)"""


def qty_prompt_mut(prompt: str) -> str:
    """Strip the v2 qty/qty_delta rule paragraph, append the explicit-tools rule."""
    import re
    out = re.sub(r"- QUANTITY EDITS:.*?\n(?=- )", "", prompt, flags=re.DOTALL)
    return out + QTY_TOOLS_PROMPT


# ---------- contract registry ----------

class Contract:
    def __init__(self, name, schemas_fn, cart_cls, prompt_suffix="", prompt_mut=None):
        self.name = name
        self.schemas_fn = schemas_fn
        self.cart_cls = cart_cls
        self.prompt_suffix = prompt_suffix
        self.prompt_mut = prompt_mut

    def schemas(self):
        return self.schemas_fn()

    def cart(self, initial):
        return self.cart_cls(initial)

    def transform_prompt(self, prompt: str) -> str:
        if self.prompt_mut:
            prompt = self.prompt_mut(prompt)
        return prompt + self.prompt_suffix


CONTRACTS = {
    "C0": Contract("C0", tool_schemas, Cart),
    "C1_oneshot": Contract("C1_oneshot", tool_schemas, Cart, prompt_suffix=ROW_SPLIT_ONESHOT),
    "C2_split_tool": Contract("C2_split_tool", schemas_split_tool, CartSplit,
                              prompt_suffix=SPLIT_TOOL_PROMPT),
    "qty_tools": Contract("qty_tools", schemas_qty_tools, CartQtyTools,
                          prompt_mut=qty_prompt_mut),
}
