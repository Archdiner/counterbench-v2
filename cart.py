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

# Circuit breaker: no task should ever need more than this many tool calls.
# h072-r1-style runaway loops (gemma4-e2b emitted 240 events on one clip)
# are a pathology, not a strategy — truncate batch emissions and halt
# streaming loops here rather than letting them distort telemetry.
MAX_EVENTS_PER_TASK = 25


def bounded_calls(calls: list, max_events: int = MAX_EVENTS_PER_TASK):
    """Truncate one task's tool-call list at the circuit breaker.
    Returns (kept_calls, tripped). tripped=True means the model attempted
    a runaway — callers should record that in the trace usage/stop_reason."""
    if len(calls) <= max_events:
        return calls, False
    return list(calls[:max_events]), True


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

    def _check_compat(self, menu: Menu, mods: list[str]) -> None:
        conflict = menu.incompatible_conflict(mods)
        if conflict:
            raise ToolError(
                f"incompatible modifiers {conflict[0]!r}+{conflict[1]!r} on one line "
                f"(mutually exclusive per menu.incompatible_modifiers) — "
                f"request_clarification(incompatible_modifier) instead")

    def add_item(self, menu: Menu, sku_id: Any, qty: Any = 1, mods: Any = None) -> None:
        sku = self._norm_sku(menu, sku_id)
        q = self._qty(qty)
        ms = self._norm_mods(menu, mods)
        self._check_compat(menu, ms)
        for ln in self.lines:
            if ln.sku_id == sku and ln.mods == ms:
                ln.qty += q
                return
        self.lines.append(CartLine(sku_id=sku, qty=q, mods=ms))

    def update_item(self, menu: Menu, line_index: Any, qty: Any = None,
                    qty_delta: Any = None, add_mods: Any = None, remove_mods: Any = None) -> None:
        """qty is ABSOLUTE ('make it 2' -> qty=2); qty_delta is RELATIVE
        ('add 2 more' -> qty_delta=+2, 'drop one' -> qty_delta=-1).
        Passing both is a schema error — the harness never guesses which
        the model meant. A relative result below 1 is an error too: removing
        the last unit of a line is remove_item's job, not update_item's."""
        # zero-value tolerance: structured-output models emit the full schema
        # with zero/empty defaults (qty_delta:0 alongside qty:2). A zero delta
        # is semantically a no-op — treat it as absent, not as a conflict.
        # (harness audit h001: every split died here — updates rejected as
        # "mutually exclusive" because the model filled both fields)
        if qty_delta == 0:
            qty_delta = None
        if qty is not None and qty_delta is not None:
            raise ToolError("qty and qty_delta are mutually exclusive — "
                            "absolute vs relative is the model's decision")
        i = self._idx(line_index)
        ln = self.lines[i]
        if qty is not None:
            ln.qty = self._qty(qty)
        elif qty_delta is not None:
            d = qty_delta if isinstance(qty_delta, int) and not isinstance(qty_delta, bool) else None
            if d is None or d == 0:
                raise ToolError(f"qty_delta must be a nonzero int, got {qty_delta!r}")
            newq = ln.qty + d
            if newq < 1:
                raise ToolError(f"qty_delta {d} on qty {ln.qty} drops below 1 — use remove_item")
            ln.qty = newq
        adds = self._norm_mods(menu, add_mods)
        rms = self._norm_mods(menu, remove_mods)
        ln.mods = sorted((set(ln.mods) | set(adds)) - set(rms))
        self._check_compat(menu, ln.mods)
        # NOTE: no merge-on-update here. Unlike add_item, silently collapsing
        # a line mid-sequence would reindex later rows and corrupt subsequent
        # line_index references in the same batch emission.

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
