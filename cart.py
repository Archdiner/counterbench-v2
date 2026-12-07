"""CounterBench v2 — deterministic cart state machine + tool stubs.

The harness exposes exactly five tools. Each call executes immediately in
memory against the canonical cart and returns `ok` or a schema error.
How a system *edited* the cart is decoupled from whether the final state
is right — the grader only sees the final snapshot.
"""
from __future__ import annotations

from typing import Any

from schemas import CLARIFY_SLOTS, CartLine, Menu, OutcomeType


def normalize_slots(raw) -> list[str]:
    """missing_slot is one closed-enum value or a list of them.
    Returns the sorted deduped slot set. Raises ToolError on anything
    outside CLARIFY_SLOTS — there is no free-text clarification slot."""
    vals = raw if isinstance(raw, list) else [raw]
    out = []
    for v in vals:
        if not isinstance(v, str) or v not in CLARIFY_SLOTS:
            raise ToolError(f"missing_slot {v!r} not in {sorted(CLARIFY_SLOTS)}")
        out.append(v)
    return sorted(set(out))

TOOLS = ("add_item", "update_item", "remove_item",
         "request_clarification", "flag_unavailable")


class ToolError(Exception):
    """Raised on any schema/validation error. Message is the deterministic
    error string recorded as parse_error in the trace."""


class Cart:
    """Canonical cart: ordered list of CartLine, duplicate (sku, mods) lines
    merge by adding qty."""

    def __init__(self, initial: list[CartLine] | None = None):
        self.lines: list[CartLine] = [l.model_copy(deep=True) for l in (initial or [])]

    # ---- internals ----

    def _idx(self, i: Any) -> int:
        if not isinstance(i, int) or i < 0 or i >= len(self.lines):
            raise ToolError(f"line_index {i!r} out of range (0..{len(self.lines)-1})")
        return i

    def _norm_sku(self, menu: Menu, raw: Any) -> str:
        if not isinstance(raw, str) or not raw.strip():
            raise ToolError(f"sku_id must be a non-empty string, got {raw!r}")
        key = raw.lower().strip()
        canon = menu.alias_to_sku().get(key)
        if canon is None:
            raise ToolError(f"unknown sku {raw!r}")
        return canon

    def _norm_mods(self, menu: Menu, raw: Any) -> list[str]:
        if raw is None:
            return []
        if not isinstance(raw, list):
            raise ToolError(f"mods must be a list, got {type(raw).__name__}")
        am = menu.alias_to_mod()
        out = []
        for m in raw:
            if not isinstance(m, str):
                raise ToolError(f"modifier must be a string, got {m!r}")
            canon = am.get(m.lower().strip())
            if canon is None:
                raise ToolError(f"unknown modifier {m!r}")
            out.append(canon)
        return sorted(set(out))

    @staticmethod
    def _qty(raw: Any) -> int:
        if not isinstance(raw, int) or isinstance(raw, bool) or raw < 1:
            raise ToolError(f"qty must be a positive int, got {raw!r}")
        return raw

    # ---- the five tools ----

    def add_item(self, menu: Menu, sku_id: Any, qty: Any = 1, mods: Any = None) -> None:
        sku = self._norm_sku(menu, sku_id)
        q = self._qty(qty)
        ms = self._norm_mods(menu, mods)
        for ln in self.lines:
            if ln.sku_id == sku and ln.mods == ms:
                ln.qty += q
                return
        self.lines.append(CartLine(sku_id=sku, qty=q, mods=ms))

    def update_item(self, menu: Menu, line_index: Any, qty: Any = None,
                    add_mods: Any = None, remove_mods: Any = None) -> None:
        i = self._idx(line_index)
        ln = self.lines[i]
        if qty is not None:
            ln.qty = self._qty(qty)
        adds = self._norm_mods(menu, add_mods)
        rms = self._norm_mods(menu, remove_mods)
        ln.mods = sorted((set(ln.mods) | set(adds)) - set(rms))

    def remove_item(self, line_index: Any) -> None:
        del self.lines[self._idx(line_index)]

    # ---- executor ----

    def apply(self, menu: Menu, name: str, args: dict[str, Any]) -> OutcomeType:
        """Execute one raw call. Returns the outcome type for the trace.
        Raises ToolError with the deterministic error message."""
        if name in ("add_item", "update_item"):
            getattr(self, name)(menu, **args)
            return OutcomeType.state_mutation
        if name == "remove_item":
            self.remove_item(**args)
            return OutcomeType.state_mutation
        if name == "request_clarification":
            slots = normalize_slots(args.get("missing_slot"))  # raises ToolError
            if not slots:
                raise ToolError("request_clarification needs missing_slot")
            return OutcomeType.clarification
        if name == "flag_unavailable":
            phrase = args.get("raw_phrase")
            if not isinstance(phrase, str) or not phrase:
                raise ToolError("flag_unavailable needs raw_phrase")
            return OutcomeType.unavailable
        raise ToolError(f"unknown tool {name!r}")

    def snapshot(self) -> list[CartLine]:
        return [l.model_copy(deep=True) for l in self.lines]
