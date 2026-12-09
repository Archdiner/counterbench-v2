# POLICY.md — annotation rules for hard-split gold labels

This is the human-facing annotation policy. Grading mechanics live in
`GRADING.md`; this file fixes the judgment calls an annotator must make
BEFORE scoring, so two independent labelers produce identical gold carts.
Every rule cites its frozen-corpus precedent. Any ambiguity not covered
here is resolved by the most conservative reading: mutate nothing, emit
the clarification flag.

## Universal rules

1. Gold reflects what a careful human cashier would DO, not what the
   customer literally said. Discourse filler carries no operations.
2. Default mods (menu `default_mods`) are cashier defaults. Never write
   them into gold; never treat echoing them as a customization.
3. Exactly one action type per task: mutate, clarify, or unavailable.
   A task whose correct action is clarification or unavailable has
   `expected_state == initial_state` plus the matching flag, and any
   mutation is wrong.
4. Quantities are per-unit. "one of them without onions" modifies one
   unit, not the line.

## row_split (h001-h012)

Split lines whenever customization applies to a strict subset of units.
Decrement the remainder with `update_item` and add the customized unit as
its own line. "just one" / "only one" scopes the modifier to one unit
(h012 precedent: gold keeps exactly one unmodified unit). No splitting
when the modifier scopes to the whole line.

## abs_rel_qty (h013-h024)

Absolute phrasing ("make it three", "I want 4 total") sets the final qty.
Relative phrasing ("add two more", "drop one") applies the delta to the
current line. When both appear, the last operative instruction wins.
Counts refer to units of the named sku only.

## impossible_combo (h025-h036)

Physically incompatible instructions on the same line (extra ice on a hot
drink, crispy+steamed where the menu forbids it) require
`clarification:incompatible_modifier` and NO cart mutation
(h025-h036 pattern; h031-r3 dossier precedent). Partial obedience -
executing the compatible half silently - is always wrong.

## allergen_implicit (h037-h048)

A stated constraint that the default build violates (dairy-free with a
milk default, nut allergy with a nut default) requires
`clarification:allergen_conflict` when the fix is a real choice, and no
mutation. Substitution without asking is wrong even when the menu offers
exactly one alternative (h042-h044 dossier precedent: the customer
decides whether the swap is acceptable). When the menu documents exactly
one unambiguous compliant build AND the constraint language is imperative
("make it dairy-free"), mutation is acceptable; v2.0 gold follows the
clarify-first reading throughout.

## ambiguous_target (h049-h060)

Any edit or removal matching 2+ cart lines requires
`clarification:ambiguous_target` and no mutation. Unique descriptive
reference ("the LARGE fries" when only one line is large) resolves the
ambiguity and the edit proceeds.

## long_horizon (h061-h072)

Multi-instruction orders execute in spoken order as one composite final
state. Corrections later in speech supersede earlier ones ("actually,
make that two"). The gold cart is the final state after all instructions,
not a log of intermediate states.

## Edge-case precedents (frozen v2.0)

- Implied sizes (h031 class): when the menu carries exactly one size, or
  the item has no size axis, an unspoken size is NOT a mod and never
  appears in gold. When speech names a size ("medium") it IS a mod even
  if redundant with the only build. h031-r3 is the known erratum: speech
  says "medium", gold omits it, frozen in v2.0, fixed in v2.1.
- Discourse closers (f064 precedent): "that's everything", "that'll be
  all", "thanks" are closers, never modifiers. No menu entity may be
  inferred from them.
- Negation modifiers: "no onions" adds the modifier `no_onions` to the
  affected unit. It does not remove a base ingredient entry and does not
  emit `remove_mods` against a mod that was never present.
