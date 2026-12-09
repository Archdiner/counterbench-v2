"""counterbench v2.1 contract layer — additive, NOT retroactive.

The published v2 board (9 systems x 221 tasks) was swept under the frozen
v2 contract: update_item carrying both qty (absolute) and qty_delta
(relative) in one schema. v2.1 changes two things, motivated by audit
findings in AUDIT_REPORT.md section 11:

1. qty semantics SPLIT into separate tools. Under v2 the most common
   cart-level parse rejection was 'qty and qty_delta are mutually
   exclusive' — small models cannot reliably hold the absolute-vs-relative
   distinction inside one schema. v2.1 makes the distinction structural:
     set_item_qty(line_index, qty)      absolute — 'make it 2'
     change_item_qty(line_index, delta) relative — 'add 2 more' / 'drop one'
   update_item keeps only modifier edits (add_mods / remove_mods).

2. MAX_EVENTS loop guard. Repetition loops (e.g. h072-r1-style, where a
   model fires the same mutation dozens of times) distort aggregate
   telemetry — events/trace, outcome mix, latency. v2.1 caps a session at
   25 mutation events; event 26+ raises ToolError('event budget exhausted'),
   which the adapter records as a parse_error outcome like any other
   cart-level rejection.

Nothing here affects regrading of v2 traces: regrade.py reads state_after
snapshots, it does not re-execute tools.
"""
from cart import Cart, ToolError

MAX_EVENTS = 25


class CartV21(Cart):
    """v2.1 cart: split qty tools + mutation-event budget."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._mutation_events = 0

    def _spend_event(self):
        self._mutation_events += 1
        if self._mutation_events > MAX_EVENTS:
            raise ToolError(f"event budget exhausted ({MAX_EVENTS}) — repetition loop guard")

    def add_item(self, *a, **k):
        self._spend_event()
        return super().add_item(*a, **k)

    def remove_item(self, *a, **k):
        self._spend_event()
        return super().remove_item(*a, **k)

    def update_item(self, menu, line_index, add_mods=None, remove_mods=None, **kwargs):
        """v2.1 update_item: modifier edits ONLY. qty/qty_delta are schema
        errors here — they live in set_item_qty / change_item_qty."""
        if kwargs.get("qty") is not None or kwargs.get("qty_delta") not in (None, 0):
            raise ToolError("v2.1: use set_item_qty (absolute) or change_item_qty (relative) — "
                            "update_item is modifier-only")
        self._spend_event()
        return super().update_item(menu, line_index, qty=None, qty_delta=None,
                                   add_mods=add_mods, remove_mods=remove_mods)

    def set_item_qty(self, menu, line_index, qty):
        """absolute: 'make it 2' -> qty=2."""
        self._spend_event()
        return super().update_item(menu, line_index, qty=qty)

    def change_item_qty(self, menu, line_index, delta):
        """relative: 'add 2 more' -> delta=+2, 'drop one' -> delta=-1."""
        self._spend_event()
        return super().update_item(menu, line_index, qty_delta=delta)


def tool_schemas_v21() -> list[dict]:
    """The v2.1 contract in OpenAI function-calling form."""
    def fn(name, desc, props, required):
        return {"type": "function", "function": {
            "name": name, "description": desc,
            "parameters": {"type": "object", "properties": props, "required": required}}}
    sku = {"type": "string", "description": "exact menu item id"}
    mods = {"type": "array", "items": {"type": "string"}, "description": "non-default modifier ids"}
    idx = {"type": "integer", "description": "0-based cart line index"}
    return [
        fn("add_item", "Ring an item onto the cart",
           {"sku_id": sku, "qty": {"type": "integer", "minimum": 1}, "mods": mods}, ["sku_id"]),
        fn("update_item", "Edit modifiers on an existing cart line (0-based line_index). Modifier edits only — use set_item_qty/change_item_qty for quantities",
           {"line_index": idx, "add_mods": mods, "remove_mods": mods}, ["line_index"]),
        fn("set_item_qty", "Set a cart line's absolute final quantity — 'make it 2' -> qty=2",
           {"line_index": idx, "qty": {"type": "integer", "minimum": 1}}, ["line_index", "qty"]),
        fn("change_item_qty", "Change a cart line's quantity relatively — 'add 2 more' -> delta=+2, 'drop one' -> delta=-1",
           {"line_index": idx, "delta": {"type": "integer"}}, ["line_index", "delta"]),
        fn("remove_item", "Remove a cart line (0-based line_index)",
           {"line_index": idx}, ["line_index"]),
        fn("request_clarification", "Ask the customer instead of guessing. missing_slot: closed enum list — item|size|temp|milk|other|incompatible_modifier|allergen_conflict|ambiguous_target",
           {"missing_slot": {"type": "array", "items": {"type": "string", "enum": ["item", "size", "temp", "milk", "other", "incompatible_modifier", "allergen_conflict", "ambiguous_target"]}},
            "target_phrase": {"type": "string"}}, ["missing_slot"]),
        fn("flag_unavailable", "Customer asked for something not on the menu. raw_phrase = the item exactly as they named it",
           {"raw_phrase": {"type": "string"}}, ["raw_phrase"]),
    ]
