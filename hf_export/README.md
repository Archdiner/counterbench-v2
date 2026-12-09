---
license: cc-by-4.0
task_categories:
  - automatic-speech-recognition
language:
  - en
size_categories:
  - n<1K
configs:
  - config_name: tasks
    data_files:
      - split: hard
        path: hard.jsonl
      - split: fill
        path: fill.jsonl
  - config_name: results
    data_files:
      - split: core
        path: results_v2_core.jsonl
      - split: ablations
        path: results_v2_ablations.jsonl
tags:
  - benchmark
  - voice-ai
  - tool-use
  - audio-llm
pretty_name: CounterBench v2
---

# CounterBench v2

Deterministic benchmark for voice-driven cart editing. Systems hear a spoken
order modification and must drive a cart state machine to the correct final
state through tool calls. Exact-match scoring against gold carts, no LLM
judges.

## Splits

| split | rows | content |
|---|---|---|
| hard | 72 | task definitions, 6 capabilities x 12, noise regimes R0-R4 |
| fill | 149 | task definitions, 30 base templates x 5 regimes minus no-op controls |
| results core | 2,210 | scored runs, 10 systems x 221 tasks |
| results ablations | 174 | causal ablation runs (Tier 2) |
| menu.json | 2 | menu definitions (items, modifiers, defaults) |

## Task schema (hard.jsonl, fill.jsonl)

| field | type | description |
|---|---|---|
| task_id | string | e.g. h001-r0 (hard, regime 0) or f019-r0 (fill) |
| menu_id | string | menu key into menu.json |
| initial_state | object | cart state before the spoken edit |
| expected_state | object | gold cart after correct execution |
| expected_flags | list | gold behavioral flags the system must emit (for example clarification:incompatible_modifier); exact_match requires an exact normalized set match |
| acceptable_phrases | list | alternative gold flag phrasings accepted as equivalent where applicable |
| transcript | string | gold transcript of the spoken edit |
| clip_sha256 | string | sha256 of the frozen 16kHz mono wav |
| clip_bytes | int | wav size in bytes |
| metadata | object | capability tags, template id, regime, accent |

Audio is excluded from this bundle: the dataset carries metadata, transcripts,
gold states and full model traces only. R0/master clips (pure TTS) ship in the
GitHub repository; R1-R4 mixed clips are license-gated and regenerate locally
from sha256-pinned noise beds with pinned recipes (`clip_sha256` pins the exact
expected content after regeneration).

## Results schema (results_v2_core.jsonl)

| field | description |
|---|---|
| system_id | adapter identifier, e.g. cascade-deepgram+gpt-6.1-sol |
| task_id | task key |
| exact_state | final cart matches gold (primary metric) |
| exact_strict | exact_state AND zero parse errors |
| item_f1, mod_f1 | partial-credit F1 on items / modifiers |
| tap_distance | tool-call-aware edit distance to gold |
| n_events | tool-call events in the run |
| parse_errors | schema rejections |
| latency_ms, cost_usd | wall time and billed cost |
| runaway | true if events exceeded the 25-event circuit breaker |
| cop_out, guessed, phantom | behavioral flags |

## Audio provenance and licensing

- Speech: ElevenLabs TTS, paid subscription with commercial usage rights,
  frozen clips. Voice design in the repo's dataset/VOICES.md.
- Noise beds: DEMAND (CC BY-SA 3.0, doi:10.5281/zenodo.1227121) and WHAM!
  (CC BY-NC 4.0) are not redistributed; they are fetched locally and pinned by
  sha256. Self-recorded v1 counter tapes are project-internal.
- License inheritance for locally regenerated audio: R1 mixes inherit WHAM!
  CC BY-NC 4.0 (non-commercial); R2 and R4 mixes inherit DEMAND CC BY-SA 3.0
  (share-alike). R3 crosstalk clips are withdrawn and cannot regenerate.
  R0/master clips are redistributable. See LICENSES.md in the repo.
- Metadata, transcripts, gold states, task definitions and results in this
  dataset: CC BY 4.0. Benchmark code: MIT.

## Benchmark summary (v2.0)

hard exact_state, top systems: luna text-oracle 75.0, gpt-audio-1.5 73.6,
sol text-oracle 70.8, sol cascade 66.7. Open weights: gemma4-e4b 38.9,
lfm3-audio-2b 20.8, gemma4-e2b 19.4, qwen2.5-omni-7b 11.1. Full scoreboard,
confidence intervals and causal ablations in the repository reports.

Known erratum frozen in v2.0: h031-r3 speaks "medium" but gold omits it;
fixed in v2.1.

## Citation

```bibtex
@misc{counterbenchv2,
  title  = {CounterBench v2: A Deterministic Benchmark for Voice-Driven Cart Editing},
  author = {Rizvi, Syed Asad},
  year   = {2026},
  note   = {v2.0}
}
```
