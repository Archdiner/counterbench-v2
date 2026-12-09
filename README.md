# CounterBench v2

A deterministic benchmark for voice-driven cart editing. Systems hear a spoken
restaurant order modification (synthetic TTS mixed into real noise beds across
five SNR regimes) and must drive a cart state machine to the correct final state
through tool calls. Scoring is exact-match against gold carts, with no LLM
judges anywhere in the loop.

```
audio clip  ->  system under test  ->  tool calls  ->  cart state machine
                                                        |
                        gold cart  <-  deterministic diff
```

- 221 frozen tasks: 72 hard (6 capabilities x 12, noise regimes R0-R4) + 149 fill
  (30 base templates x 5 regimes, minus no-op controls)
- 10 systems across 4 classes: audio-native APIs, STT+LLM cascades, matched
  text-oracles (upper bounds), open-weight audio models
- 2,210 scored core runs (exact_state, exact_strict, item/mod F1, TAP distance,
  events, latency, cost) plus 148 causal ablation runs
- all scoring, statistics and reports regenerate offline from committed data
- dataset mirror: [huggingface.co/datasets/carneasado/counterbench-v2](https://huggingface.co/datasets/carneasado/counterbench-v2)

## v2.0 scoreboard

exact = exact_state (final cart matches gold). strict = exact_state AND zero
parse errors. orderable = fill exact excluding the 15 no-op negative controls.
CI95 = Wilson (hard, n=72). Full per-capability matrix, bootstrap CIs and
McNemar pairs in [reports/telemetry_v2_tier1.md](reports/telemetry_v2_tier1.md).

| system | class | hard exact | hard strict | hard CI95 | fill exact | fill strict | fill orderable | events med/p95 | p50 ms | p95 ms | $/sweep |
|---|---|---|---|---|---|---|---|---|---|---|---|
| gpt-audio-1.5 | audio-native API | 73.6 | 73.6 | 62.4-82.4 | 92.6 | 83.2 | 92.5 | 1/4 | 2104 | 3583 | 0.82 |
| sol text-oracle | oracle (text upper bound) | 70.8 | 65.3 | 59.5-80.1 | 97.3 | 97.3 | 97.0 | 1/7 | 4628 | 19267 | 2.22 |
| luna text-oracle | oracle (text upper bound) | 75.0 | 69.4 | 63.9-83.6 | 93.3 | 91.3 | 92.5 | 1/4 | 2627 | 19553 | 0.08 |
| sol cascade | STT+LLM cascade | 66.7 | 62.5 | 55.2-76.5 | 96.0 | 96.0 | 95.5 | 1/7 | 4845 | 18925 | 1.97 |
| luna cascade | STT+LLM cascade | 59.7 | 55.6 | 48.2-70.3 | 89.3 | 89.3 | 89.6 | 1/5 | 3246 | 19779 | 0.21 |
| inkling | batch audio API | 55.6 | 55.6 | 44.1-66.5 | 87.9 | 87.9 | 86.6 | 1/2 | 3582 | 19028 | 0.00 |
| gemma4-e4b | open audio-native 4B | 38.9 | 38.9 | 28.5-50.4 | 61.7 | 57.0 | 63.4 | 1/5 | 1878 | 3122 | 0.00 |
| gemma4-e2b | open audio-native 2B | 19.4 | 19.4 | 12.0-30.0 | 49.7 | 48.3 | 52.2 | 1/5 | 1732 | 2844 | 0.00 |
| lfm3-audio-2b | open audio-native 2B | 20.8 | 20.8 | 13.1-31.6 | 37.6 | 34.9 | 38.8 | 1/3 | 1890 | 3389 | 0.01 |
| qwen2.5-omni-7b | open omni 7B | 11.1 | 11.1 | 5.7-20.4 | 47.0 | 47.0 | 41.0 | 1/3 | 1933 | 3803 | 0.00 |

Headline gaps at n=72 are mostly not statistically significant after
Holm-Bonferroni correction; the one significant paired comparison is scaling
(gemma4-e4b vs e2b, p=0.0005). Treat single-number leaderboard deltas with
the caution the CIs imply.

## Causal findings (Tier 2)

Three controlled ablations isolate what the capability cells actually measure.
Full report: [reports/tier2_causal_ablations.md](reports/tier2_causal_ablations.md).

**Exp 1: acoustic tax vs reasoning ceiling.** Running each cascade's exact LLM
on clean gold transcripts (identical prompt and schema, STT bypassed) splits
total error into reasoning ceiling plus acoustic tax. The tax is
backbone-dependent: sol loses 3 of 72 oracle passes in cascade (gross 4.2%,
net -4.2pt, ns) while luna loses 13 of 72 (gross 18.1%, net -15.3pt, exact
McNemar p=0.0074). On long_horizon, sol's oracle and cascade tie at 50%:
zero acoustic tax, so multi-event edit planning is a pure reasoning ceiling.

**Exp 2: row_split is an affordance gap.** One worked example in the prompt
lifts gpt-audio-1.5 from 8% to 58% and gemma4-e4b from 0% to 50% on hard
row_split; a deterministic split_line tool achieves the same. The residual
failure is semantic: 38% of gpt-audio's split_line calls invert add/remove
polarity on negative modifiers, and 33% of gemma4-e4b's misread negation as
ingredient removal. The blind spot is real under the frozen contract but
closable by contract design.

**Exp 3: the qty/qty_delta mutex was pure schema friction.** 100% of baseline
abs_rel_qty parse errors are models filling both mutually exclusive fields in
one call. Splitting into set_item_qty/adjust_item_qty sends parse errors to
zero across all six tested systems and lifts exactness +8 to +33pt, with both
text-oracles reaching 100%. The mutex punished exactly the behavior careful
reasoning produces.

## Quickstart

```
pip install -r requirements.txt
python3 -m pytest tests/ -q          # 100+ unit tests, offline
python3 regrade.py                   # rescore all committed traces -> results/rows_v2.json
python3 stats.py                     # Wilson/bootstrap CIs, McNemar -> results/summary_v2.json
python3 scenarios/telemetry_export.py  # regenerate reports/telemetry_v2_tier1.md
```

Every published number regenerates from the committed traces with those four
commands. No API keys needed for verification; keys are only required to run
new sweeps.

## Running your own system

1. Write an adapter in `adapters/` implementing `run_task(task, cart, ...)`
   that plays `dataset/tasks/<id>/clip.wav` (or its transcript for text
   oracles) and emits tool calls against the cart contract in `schemas.py`.
   See `adapters/open_audio.py` for the audio-native pattern and
   `adapters/cascade.py` for STT+LLM.
2. Run the sweep: `python3 scenarios/run_sweep.py --system <adapter>` (or the
   system-specific entry point documented in the adapter).
3. Score offline: `python3 regrade.py` then compare against the archived
   systems in `results/rows_v2.json`.

The corpus is frozen: do not regenerate clips or edit gold labels when
benchmarking for comparability.

## Layout

```
dataset/        tasks (clip.wav + task.json + script.txt), menus, noise beds
adapters/       system adapters (audio-native, cascade, oracle, batch)
traces/         archived raw tool-call traces per system
results/        rows_v2.json, summary_v2.json, ablation archives
ablations/      Tier 2 experiment contracts and runner
scenarios/      sweep, statistics and report generators
reports/        telemetry_v2_tier1.md, tier2_causal_ablations.md
docs/           AUDIT_REPORT.md (deep analysis), tier1_audit_dossier.md
tests/          offline unit tests
scripts/        release tooling (aggregate, hf export, web export)
```

## Limitations and v2.1 roadmap

- **Synthetic speech.** Clips are ElevenLabs TTS over DEMAND/WHAM and
  self-recorded noise beds. They control SNR and content exactly but are not
  human speakers; accents are synthesized approximations.
- **Small cells.** n=12 per hard capability cell means wide Wilson intervals;
  the benchmark is powered for large effects, not 5pt leaderboard gaps.
- **Known gold erratum.** h031-r3 speaks the word "medium" but the gold cart
  omits it (documented in docs/tier1_audit_dossier.md). Frozen in v2.0 for
  comparability; fixed in v2.1.
- **v2.1 plans.** n=30 balanced expansion per capability cell, split qty
  tools as the default contract (exp3), human-speaker validation slice,
  documented h031 gold fix, loop-guarded harness by default.

## Citation

```bibtex
@misc{counterbenchv2,
  title  = {CounterBench v2: A Deterministic Benchmark for Voice-Driven Cart Editing},
  author = {CounterBench authors},
  year   = {2025},
  note   = {v2.0},
  url    = {https://github.com/Archdiner/counterbench-v2}
}
```

## Documentation map

- [docs/AUDIT_REPORT.md](docs/AUDIT_REPORT.md): full analysis, autopsies, cost and latency
- [reports/telemetry_v2_tier1.md](reports/telemetry_v2_tier1.md): Tier 1 statistics (CIs, McNemar, events)
- [reports/tier2_causal_ablations.md](reports/tier2_causal_ablations.md): causal ablation report
- [docs/tier1_audit_dossier.md](docs/tier1_audit_dossier.md): 4-cluster gold/task audit
- [GRADING.md](GRADING.md): grading semantics and edge cases
- [LICENSES.md](LICENSES.md): code, audio, noise bed and results licensing
- Live leaderboard: [counterbench.vercel.app](https://counterbench.vercel.app)
- HuggingFace dataset: [huggingface.co/datasets/carneasado/counterbench-v2](https://huggingface.co/datasets/carneasado/counterbench-v2) (mirrored locally in `hf_export/`, regenerated by `scripts/export_hf.py`)
