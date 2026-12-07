"""CounterBench v2 — deterministic grader. Pure Python, zero LLM judges.

Metrics:
  exact_match        — final cart == expected_state (multiset over
                       (sku_id, qty, sorted non-default mods)) AND
                       emitted flags == expected_flags.
  item_f1            — F1 over (sku_id, qty) ignoring mods.
  mod_f1             — macro F1 over mod sets on sku-matched lines.
  tap_distance       — min UI edits to fix the final cart (see GRADING.md).
"""
from __future__ import annotations

from collections import Counter

from schemas import CartLine, Menu, TaskFixture


# ---------- normalization ----------

def normalize(lines: list[CartLine], menu: Menu) -> Counter:
    """Canonical multiset of (sku_id, qty, mods-tuple) with default mods
    stripped (menu.default_mods are cashier defaults, not customizations)."""
    out: Counter = Counter()
    for ln in lines:
        mods = tuple(sorted(set(ln.mods) - menu.default_mods(ln.sku_id)))
        out[(ln.sku_id, ln.qty, mods)] += 1
    return out


def _norm_phrase(s: str) -> str:
    """lowercase, drop leading articles, collapse whitespace — so
    'a chocolate milkshake' == 'Chocolate Milkshake'."""
    parts = s.lower().split()
    while parts and parts[0] in ("a", "an", "the"):
        parts = parts[1:]
    return " ".join(parts)


def normalize_flags(emitted: list[str]) -> set[str]:
    out = set()
    for f in emitted:
        kind, _, phrase = f.partition(":")
        out.add(f"{kind}:{_norm_phrase(phrase)}")
    return out


# ---------- metrics ----------

def flags_match(emitted: list[str], expected: list[str]) -> bool:
    """unavailable: exact after normalization (item-as-spoken rule).
    clarification: every gold slot must appear as a token in some emitted
    clarification's missing_slot — asking for MORE detail than strictly
    required is correct behavior, not a different answer. Extra emitted
    flags of either kind still fail (no spam-flagging)."""
    em, ex = normalize_flags(emitted), normalize_flags(expected)
    em_un = {f for f in em if f.startswith("unavailable:")}
    ex_un = {f for f in ex if f.startswith("unavailable:")}
    if em_un != ex_un:
        return False
    em_cl = [f.split(":", 1)[1] for f in em if f.startswith("clarification:")]
    ex_cl = [f.split(":", 1)[1] for f in ex if f.startswith("clarification:")]
    if len(em_cl) != len(ex_cl):
        return False
    em_tokens = set()
    for slot in em_cl:
        em_tokens |= {t for t in slot.replace(",", " ").split() if t not in ("and", "or", "the", "a")}
    return all(g in em_tokens for g in ex_cl)


def exact_match(final: list[CartLine], emitted_flags: list[str],
                task: TaskFixture, menu: Menu) -> bool:
    return (normalize(final, menu) == normalize(task.expected_state, menu)
            and flags_match(emitted_flags, task.expected_flags))


def item_f1(final: list[CartLine], task: TaskFixture) -> float:
    """F1 over unit (sku_id) instances scaled by qty.
    Both-empty (correct noop) = 1.0; empty-vs-nonempty = 0.0."""
    if not task.expected_state:
        return 1.0 if not final else 0.0
    if not final:
        return 0.0
    pred, gold = Counter(), Counter()
    for ln in final:
        pred[ln.sku_id] += ln.qty
    for ln in task.expected_state:
        gold[ln.sku_id] += ln.qty
    tp = sum(min(pred[k], gold[k]) for k in pred.keys() & gold.keys())
    if not tp:
        return 0.0
    p = tp / sum(pred.values())
    r = tp / sum(gold.values())
    return 2 * p * r / (p + r)


def _align(pred: list[CartLine], gold: list[CartLine]) -> list[tuple[CartLine | None, CartLine | None]]:
    """Greedy sku-aware alignment for mod_f1 and tap_distance."""
    pairs: list[tuple[CartLine | None, CartLine | None]] = []
    pool = list(gold)
    for p in pred:
        best, best_i = None, -1
        for j, g in enumerate(pool):
            if g.sku_id != p.sku_id:
                continue
            score = -len(set(p.mods) ^ set(g.mods))
            if best is None or score > best:
                best, best_i = score, j
        if best_i >= 0:
            pairs.append((p, pool.pop(best_i)))
        else:
            pairs.append((p, None))
    pairs += [(None, g) for g in pool]
    return pairs


def mod_f1(final: list[CartLine], task: TaskFixture, menu: Menu) -> float:
    """Macro F1 over non-default mod sets on sku-matched lines only.
    Lines with no sku counterpart count 0 toward the divisor."""
    if not task.expected_state:
        return 1.0 if not final else 0.0
    scores = []
    for p, g in _align(final, task.expected_state):
        if g is None or p is None:
            scores.append(0.0)
            continue
        pm = set(p.mods) - menu.default_mods(p.sku_id)
        gm = set(g.mods) - menu.default_mods(g.sku_id)
        if not pm and not gm:
            scores.append(1.0)
        elif not pm or not gm:
            scores.append(0.0)
        else:
            tp = len(pm & gm)
            if tp == 0:
                scores.append(0.0)
                continue
            pr, rc = tp / len(pm), tp / len(gm)
            scores.append(2 * pr * rc / (pr + rc))
    return sum(scores) / len(scores)


def tap_distance(final: list[CartLine], target: list[CartLine],
                 menu: Menu | None = None) -> int:
    """Min UI edits to turn `final` into `target`.
    Costs: add line=1, remove line=1, fix qty=1, add/remove a mod=1.
    Default mods are ignored (never an error) when menu is given."""
    cost = 0
    for p, g in _align(final, target):
        if p is None:
            cost += 1
            continue
        if g is None:
            cost += 1
            continue
        strip = menu.default_mods(p.sku_id) if menu else set()
        pm = set(p.mods) - strip
        gm = set(g.mods) - strip
        cost += int(p.qty != g.qty) + len(pm ^ gm)
    return cost


# ---------- convenience ----------

def grade(final: list[CartLine], emitted_flags: list[str],
          task: TaskFixture, menu: Menu) -> dict:
    return {
        "exact_match": float(exact_match(final, emitted_flags, task, menu)),
        "item_f1": item_f1(final, task),
        "mod_f1": mod_f1(final, task, menu),
        "tap_distance": tap_distance(final, task.expected_state, menu),
    }
