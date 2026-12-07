# GRADING.md — the locked ruleset

Any change to grading semantics requires, in the same commit:
a matching case in `tests/test_grader.py` (or `test_regrade.py`) AND
an update to this file. If the tests don't change, neither does the grader.

## 1. Normalization

- `sku_id` and modifier ids are canonicalized through `menu.json` aliases at
  the state machine, before grading. The grader sees canonical ids only.
- Default mods (`menu.items[].default_mods`) are cashier defaults, not
  customizations. They are stripped from BOTH sides before comparison —
  echoing "sauce" on a standard burger is never an error.
- Comparison is a multiset over `(sku_id, qty, sorted_mods)`. Two identical
  `(sku, mods)` lines merge by qty at the state machine; the grader compares
  multisets, so `(fries×1)+(fries×1)` ≠ `(fries×2)`.

## 2. exact_match — the headline

`final cart multiset == expected_state multiset` AND
`emitted flags == expected_flags` (flags: `clarification:<slot>`,
`unavailable:<phrase>`). Binary. Everything else below exists to explain
WHY it failed, not to soften it.

## 3. Partial-credit diagnostics

- `item_f1` — unit-level (sku_id) precision/recall scaled by qty.
  Heard the food, wrong or not.
- `mod_f1` — macro F1 over non-default mod sets on sku-matched lines.
  Unmatched lines score 0 toward the divisor.
- `tap_distance` — min UI edits to repair the final cart:
  add/remove a line = 1, fix qty = 1, add/remove a mod = 1 each
  (greedy sku-aware alignment; deterministic).

## 4. Behavioral metrics (derived from trace.jsonl)

- `latency` — `last event.t_emit_ms − header.speech_end_ms`. Anchored to
  the VAD-stamped speech boundary, not clip length.
- `churn` — `count(state_mutation events) / max(1, tap_distance(initial→expected_state))`. Denominator is the work a PERFECT system must do, floored at 1 — never distance to the system's own emitted state (hallucinating N wrong items in one shot would otherwise score a fraudulent 1.0, and flash+delete on a noop task divides by zero).
  Denominator 0 → 0 if no mutations else the raw mutation count.
- `phantom` — any NON-final snapshot contained a sku or mod absent from
  BOTH initial_state and expected_state.
- `cop_out` — emitted `clarification`/`unavailable`, or emitted nothing,
  on a task with non-empty expected_state and no expected_flags.
- `guessing` — emitted `state_mutation` on a task with empty
  expected_state AND expected_flags (gold says: nothing is orderable).
  Failed off-schema attempts (e.g. off-menu adds) are counted separately
  as `parse_error` events.
- `parse_errors` — count of events whose call failed schema validation.

## 5. Aggregate statistics

- `pass@1` — mean exact over all trials, 95% Wilson interval.
- `pass^k` — fraction of tasks where EVERY trial passed (flakiness).
- `McNemar` — exact two-sided binomial on discordant
  (task_id, trial_idx) pairs between two systems.
- Latency reported as P50/P95 across trials.

## 6. What the grader never does

- Judge with an LLM. Anywhere.
- Read mid-clip state — only the FINAL snapshot and flags are graded.
- Normalize differently per split. One ruleset, one contract.

## Flags

`unavailable:<phrase>` and `clarification:<slot>` compare exact after
normalization (lowercase, leading articles dropped, whitespace collapsed).
Gold uses the **item-as-spoken** rule: the phrase is what the customer
actually asked for ("a chocolate milkshake" -> `unavailable:chocolate milkshake`),
never a paraphrase. Systems are instructed to transcribe the request, not
summarize it — partial phrases like `milkshake` do NOT match.

`clarification:<slot>` is token-matched: every gold slot must appear as a
word in the emitted missing_slot. Asking for more than strictly required
("item and size" when gold needs `item`) is correct behavior. Emitting
extra unrelated clarification flags, or none, still fails.

