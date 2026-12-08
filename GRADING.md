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
  Heard the food, wrong or not. **Null (not 1.0) when both carts are
  empty** — correct noops earn nothing here; empty-cart behavior is
  graded by exact_match / cop_out / guessing. Aggregates report n.
- `mod_f1` — macro F1 over non-default mod sets on sku-matched lines.
  Unmatched lines score 0 toward the divisor. **Null when neither side
  carries any non-default modifier** — there is nothing to measure.
- `tap_distance` — min UI edits to repair the final cart:
  add/remove a line = 1, fix qty = 1, add/remove a mod = 1 each
  (greedy sku-aware alignment; deterministic).

## 4. Behavioral metrics (derived from trace.jsonl)

- `latency` — `last event.t_emit_ms − header.speech_end_ms`. Anchored to
  the VAD-stamped speech boundary, not clip length.
- `wasted_mutations` — `max(0, total_mutations − tap_distance(initial→final_emitted))`.
  Uniform-zero UI thrash: 0 always means zero wasted edits, for orders and
  noops alike. A phantom flash+delete costs 2. Hallucinating N wrong items
  in one shot costs 0 HERE — correctness is punished by exact_match /
  item_f1 / tap_distance; thrash and correctness stay orthogonal.
  **Streaming-only metric**: batch adapters emit all calls at one instant —
  intermediate snapshots are call-ordering artifacts, never visible UI.
  Traces whose events share a single `t_emit_ms` report `n/a` for
  wasted_mutations AND phantom, so 0 is never mistaken for proof of
  no hallucination.
- `phantom` — any NON-final snapshot contained a sku or mod absent from
  BOTH initial_state and expected_state.
- `cop_out` — emitted `clarification`/`unavailable`/`empty_noop` (or
  nothing at all) on a task with non-empty expected_state and no
  expected_flags. The RATE divides strictly by those eligible orderable
  tasks — flag-tasks are excluded because bailing there is correct.
  Board prints `(n=…)` of eligible tasks.
- `guessing` — emitted `state_mutation` on a task with empty
  expected_state — whether it is a clarify/offmenu trap OR a plain
  negative-control noop. Ringing a burger on a menu question IS guessing.
  The RATE divides strictly by those un-orderable tasks, `(n=…)` printed.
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

`unavailable:<phrase>` — exact after normalization (lowercase, leading
articles dropped, whitespace collapsed). Gold uses the **item-as-spoken**
rule: the phrase is what the customer actually asked for. Systems must
transcribe the request, not summarize it. Because faithful transcription
still has legitimate variation, a task may declare
`acceptable_phrases: {"<gold phrase>": ["<alternate>", ...]}` — any listed
alternate passes, nothing else does. Extra emitted unavailable flags fail.

`clarification:<slot>` — slots are a CLOSED ENUM: `item | size | temp |
milk | other`. A call may carry one or a list; the canonical flag is the
sorted set joined with `+` (`clarification:item+size`). Grading is exact
set equality — asking for every slot to cover a single-slot task FAILS
(spam-clarifying is visible in cop_out_rate instead). Free-text slots are
schema errors, not clarifications.

