# CounterBench v2

A **model-agnostic voice-to-UI harness**. Any voice system plugs into one
fixed contract; everything around the model is deterministic code.

```
(initial_state, uninterrupted_audio, menu.json)  →  tool_calls  →  final_state
```

Broad input diversity (noise, accents, bystanders, messy phrasing),
ultra-narrow task contract. The harness never polices what a system does
internally — native audio, STT+LLM cascade, hybrid all valid. Human
transcripts are quarantined (text is a `--modality text` diagnostic only).

## Layout

```
schemas.py        pydantic models: menu.json, task.json, trace.jsonl
cart.py           deterministic cart state machine + 5 tool stubs
grader.py         exact match, item F1, mod F1, tap distance — pure code
validate.py       dataset invariants + --stamp (VAD speech_end + tail)
regrade.py        THE ONLY place metrics are computed (traces → board)
dataset/          frozen fixtures: menus/*.json + tasks/<id>/{task.json,audio}
                  (SCENARIOS.md is the locked corpus design spec)
scenarios/        spine.py — builds the 10 anchor scripts x clean masters
adapters/         one file per system under test; the ONLY code that knows
                  a model exists. inkling_batch.py is the reference.
traces/           append-only run output, regraded post-hoc
tests/            locked adversarial suites — run before any leaderboard
fixtures lives in dataset/ + tests/fixtures/ (mock traces as examples)
```

## The five tools (all systems get exactly these)

```
add_item(sku_id, qty, mods)
update_item(line_index, qty, add_mods, remove_mods)
remove_item(line_index)
request_clarification(missing_slot, target_phrase)
flag_unavailable(raw_phrase)
```

Each call executes immediately against the canonical cart and returns
`ok` or a deterministic schema error. Duplicate `(sku, mods)` lines merge.

## Metrics (all post-hoc, from trace.jsonl only)

| metric | what it means |
|---|---|
| pass@1 / pass^k | exact final state + flags; pass^k = right on every trial |
| item_f1 / mod_f1 | heard the item vs heard how they wanted it |
| tap_distance | min UI edits to fix the final cart (severity, not binary) |
| latency p50/p95 | last emit − `speech_end_ms` (VAD-anchored) |
| churn | mutations emitted ÷ min edits to reach that state |
| phantom_rate | an intermediate cart briefly held an item that was never ordered |
| cop_out_rate | bailed (clarify/flag/noop) on a complete, valid order |
| guessing_rate | mutated state on a task gold calls un-orderable |
| parse_error_rate | malformed/off-schema tool attempts (incl. off-menu adds) |

## Verify

```bash
pip install pydantic
python3 tests/test_cart.py        # 11 cases
python3 tests/test_grader.py      # 12 cases
python3 tests/test_regrade.py     # 7 checks on committed mock traces
python3 tests/test_validate.py    # 7 cases on synthetic fixtures
python3 validate.py dataset/      # dataset invariants
python3 regrade.py tests/fixtures/traces --dataset dataset --compare sys-good sys-messy
```

## Hard constraints (see GRADING.md)

No LLM judging · no per-split prompts or tool schemas · no metric math
inside inference · no human transcripts near the audio path · grader
changes require matching tests + GRADING.md updates in the same commit.

## Run the reference adapter

```
pip install openai==1.82.0          # tinker OAI-compatible endpoint
export TINKER_API_KEY=...
python3 scenarios/spine.py                     # build 10 spine masters (once)
python3 adapters/inkling_batch.py --tasks all --trials 1
python3 regrade.py traces/ --dataset dataset/
```

First live spine run (tts:macos-say masters, r0-clean): inkling-batch
pass@1 90% — the one miss was dropping an explicit `iced` modifier,
exactly the modifier-precision skill the benchmark exists to measure.
`audio_origin=fixture` harness-test tasks never pool into boards.
