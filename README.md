# CounterBench v2

[![test](https://github.com/Archdiner/counterbench-v2/actions/workflows/test.yml/badge.svg)](https://github.com/Archdiner/counterbench-v2/actions/workflows/test.yml)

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
  matched text-oracles, open-weight audio models
- 2,210 scored core runs (exact_state, exact_strict, item/mod F1, TAP distance,
  events, latency, cost) plus 174 causal ablation runs (102 row_split contract arms, 72 qty-schema arms)
- all scoring, statistics and reports regenerate offline from committed data
- dataset mirror: [huggingface.co/datasets/carneasado/counterbench-v2](https://huggingface.co/datasets/carneasado/counterbench-v2)

## v2.0 scoreboard

exact = exact_state (final cart matches gold). strict = exact_state AND zero
parse errors. orderable = fill exact excluding the 15 no-op negative controls.
CI95 = Wilson (hard, n=72). Full per-capability matrix, bootstrap CIs and
McNemar pairs in [reports/telemetry_v2_tier1.md](reports/telemetry_v2_tier1.md).

Deterministic sanity baselines (computed through the grader, no model):
do-nothing (no mutations, no flags) is the trivial floor at 0.0 hard / 10.1
fill; anything below it is worse than not running at all. correct-flags-only
is the oracle-flag baseline (zero cart mutations, oracle abstention flags) at
37.5 hard / 23.5 fill — the score attributable to abstention behavior alone,
before any cart accuracy.

Execution stability (k=3 repeats, hard split, exact_state):

| system | pass@1 | pass^3 | flip rate |
|---|---|---|---|
| gpt-audio-1.5 | 73.6 | 69.4 | 6.9 |
| sol cascade | 68.1 | 66.7 | 2.8 |
| luna cascade | 63.9 | 55.6 | 18.1 |
| gemma4-e4b (self-hosted) | 38.9 | 38.9 | 0.0 |

pass@1 = mean exactness across the 3 trials; pass^3 = exact in ALL 3 trials;
flip = percent of tasks with non-uniform outcomes. All trials run at temp=0,
so this measures provider-side execution nondeterminism at fixed temperature,
not sampling variance. gemma4-e4b's flip rate of zero is the self-hosted
control: vllm is deterministic at temp=0, so every nonzero flip above is
hosted-provider noise.

| system | class | hard exact | hard strict | hard CI95 | fill exact | fill strict | fill orderable | events med/p95 | p50 ms | p95 ms | $/sweep |
|---|---|---|---|---|---|---|---|---|---|---|---|
| gpt-audio-1.5 | audio-native API | 73.6 | 73.6 | 62.4-82.4 | 92.6 | 83.2 | 92.5 | 1/4 | 2104 | 3583 | 0.82 |
| sol text-oracle | matched text oracle | 70.8 | 65.3 | 59.5-80.1 | 97.3 | 97.3 | 97.0 | 1/7 | 4628 | 19267 | 2.22 |
| luna text-oracle | matched text oracle | 75.0 | 69.4 | 63.9-83.6 | 93.3 | 91.3 | 92.5 | 1/4 | 2627 | 19553 | 0.08 |
| sol cascade | STT+LLM cascade | 66.7 | 62.5 | 55.2-76.5 | 96.0 | 96.0 | 95.5 | 1/7 | 4845 | 18925 | 1.97 |
| luna cascade | STT+LLM cascade | 59.7 | 55.6 | 48.2-70.3 | 89.3 | 89.3 | 89.6 | 1/5 | 3246 | 19779 | 0.21 |
| inkling | batch audio API | 55.6 | 55.6 | 44.1-66.5 | 87.9 | 87.9 | 86.6 | 1/2 | 3582 | 19028 | n/a |
| gemma4-e4b | open audio-native 4B | 38.9 | 38.9 | 28.5-50.4 | 61.7 | 57.0 | 63.4 | 1/5 | 1878 | 3122 | n/a |
| gemma4-e2b | open audio-native 2B | 19.4 | 19.4 | 12.0-30.0 | 49.7 | 48.3 | 52.2 | 1/5 | 1732 | 2844 | n/a |
| lfm3-audio-2b | open audio-native 2B | 20.8 | 20.8 | 13.1-31.6 | 37.6 | 34.9 | 38.8 | 1/3 | 1890 | 3389 | n/a |
| qwen2.5-omni-7b | open omni 7B | 11.1 | 11.1 | 5.7-20.4 | 47.0 | 47.0 | 41.0 | 1/3 | 1933 | 3803 | n/a |

Cost column: API-billed cost per 221-task sweep. n/a means billing is
untracked (self-hosted open weights or batch API without per-call pricing);
the open-weight sweeps were measured at roughly $0.16-0.50 per sweep in
Akash A100 GPU rental.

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
python3 -m pytest tests/ -q          # unit tests, offline:
                                     #   115 passed, 1 skipped on a fresh
                                     #   clone without external noise beds
python3 scripts/pull_beds.py && python3 scripts/render_corpus.py --verify
                                     # regenerate + hash-verify the 133
                                     # R1/R2/R4 mixed clips from masters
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
2. Sweep with your adapter's own CLI. Working examples:

   ```
   python3 adapters/open_audio.py --base-url http://host:8080/v1 \
       --model my-org/my-audio-model --name my-model
   python3 adapters/cascade.py --stt deepgram --llm my-llm-id
   python3 adapters/inkling_batch.py --model thinkingmachines/Inkling
   ```

   (`scenarios/run_sweep.py` is a thin inkling-specific batch runner kept for
   reproduction of the published inkling rows.)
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
  noise beds pulled by recipe (scripts/pull_beds.py). They control SNR and content exactly but are not
  human speakers; accents are synthesized approximations.
- **Small cells.** n=12 per hard capability cell means wide Wilson intervals;
  the benchmark is powered for large effects, not 5pt leaderboard gaps.
- **Known gold erratum.** h031-r3 speaks the word "medium" but the gold cart
  omits it (documented in docs/tier1_audit_dossier.md). Frozen in v2.0 for
  comparability; fixed in v2.1.
- **Single trial, single author.** All runs are k=1; gold labels are
  single-authored with a self-audit dossier (docs/tier1_audit_dossier.md),
  not independent multi-annotator adjudication.
- **Synthetic corpus framing.** Speech is controlled ElevenLabs TTS (15
  voices) mixed into real noise beds. That buys exact SNR and content control
  at the cost of human-speaker realism.
- **Gating bias.** Fill-corpus rendering and master verification used
  Deepgram nova-3 intelligibility checks (scenarios/render_fill.py,
  scenarios/verify_masters.py; see the f097 regeneration case), so surviving
  clips are biased toward audio a strong cascade STT can parse. The measured
  cascade acoustic tax is therefore a lower bound, not an upper bound.
- **Batch mode only.** All 10 v2.0 systems ran in batch mode. phantom and
  wasted-mutation streaming metrics are n/a for v2.0 and deferred to future
  streaming-instrumented work.
- **v2.1 plans.** n=30 balanced expansion per capability cell, split qty
  tools as the default contract (exp3), human-speaker validation slice,
  documented h031 gold fix, loop-guarded harness by default.

## Citation

```bibtex
@misc{counterbenchv2,
  title  = {CounterBench v2: A Deterministic Benchmark for Voice-Driven Cart Editing},
  author = {Rizvi, Syed Asad},
  year   = {2026},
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
