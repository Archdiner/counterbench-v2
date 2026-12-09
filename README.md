# CounterBench v2

**A model-agnostic benchmark for voice-driven UI control.** Systems hear an
uninterrupted customer order — noise, accents, bystanders, mid-order edits —
and must drive a deterministic cart through exactly five tool calls. No
transcripts, no hints: native audio, STT+LLM cascades, and hybrids all plug
into the same fixed contract.

```
(initial_state, uninterrupted_audio, menu.json)  →  tool_calls  →  final_state
```

## Headline results

221 frozen tasks (72 isolated-capability hard split · 149 acoustic-robustness
fill split), exact cart-state match, k=1, temperature 0:

| system | class | hard exact% | fill exact% | notes |
|---|---|---|---|---|
| text-oracle (ceiling) | oracle | **75** | 93 | perfect transcripts — a quarter of hard is non-acoustic |
| gpt-audio-1.5 | frontier native | **74** | 93 | best overall, worst row_split (8%) |
| sol cascade (nova-3) | cascade | **67** | 96 | best fill; STT errors cap long_horizon |
| luna cascade (nova-3) | cascade | **60** | 89 | |
| inkling-batch | frontier native | **56** | 88 | |
| gemma-4-E4B-it | open native | **39** | 62 | best open weight by far |
| LFM3-Audio-2B | open native | **21** | 38 | |
| gemma-4-E2B-it | open native | **19** | 50 | |
| Qwen2.5-Omni-7B † | open (fallback) | **11** | 47 | † floor, not native — its chat template cannot render tools |

**Two structural findings** (full analysis in [AUDIT_REPORT.md](AUDIT_REPORT.md)):

- **row_split is a universal native-audio blind spot.** Oracle 75%, cascades
  50–75%, but gpt-audio-1.5 only 8% and *every open-weight native-audio model
  0%*. Decomposing "two burgers, one without onions" into separate cart rows is
  a text-reasoning operation native-audio models never learned — structural,
  not acoustic.
- **long_horizon is frontier-exclusive.** gpt-audio-1.5 scores 100% on 25–40s
  multi-item orders with edits; cascades 50–58% (STT error accumulation);
  every open weight 0–8% (working memory over raw audio).

## Quickstart

```bash
pip install -r requirements.txt
python3 validate.py            # dataset invariants — should print all-green
python3 tests/test_cart.py     # each test file is a self-contained script
```

Run an open-weight model against the frozen corpus. Any OpenAI-compatible
audio endpoint works (vLLM shown; see [deploy/](deploy/README.md) for
self-hosting on Akash at ~$0.12/model):

```bash
# serve google/gemma-4-E4B-it with vLLM 0.35.0 (+ --tool-call-parser gemma4)
python3 adapters/open_audio.py \
  --base-url http://localhost:8000/v1 --model google/gemma-4-E4B-it \
  --name openaudio-gemma4-e4b --out traces/openaudio-gemma4-e4b
```

Models whose chat templates can't render tools (e.g. Qwen2.5-Omni) can be
measured as a floor with `--text-tool-fallback` — label them accordingly.

## Reproducing the leaderboard

Every published number regenerates from committed traces:

```bash
python3 regrade.py traces/openaudio-gemma4-e4b          # one system
python3 scenarios/hard_report.py    # per-capability matrix (reads /tmp/board.json)
python3 scenarios/fill_report.py    # regime/accent breakdowns
```

`regrade.py` is the **only** place metrics are computed — traces are
append-only facts, grading is pure deterministic code over them. The merged
board JSON + per-system exports live in [results/](results/);
[AUDIT_REPORT.md](AUDIT_REPORT.md) quotes the exact command next to every table.

## Benchmarking your own system

1. Write an adapter in `adapters/` — the only code that knows your model
   exists. Contract: stream task audio, emit calls to the five tools below,
   write `trace.jsonl` per `schemas.py`. `open_audio.py` (OpenAI-compatible
   audio) and `cascade.py` (STT+LLM) are the references.
2. Run all 221 tasks, k=1, temperature 0.
3. `python3 regrade.py traces/<your-system>` — comparable numbers in seconds.

```
add_item(sku_id, qty, mods)            remove_item(line_index)
update_item(line_index, qty, add_mods, remove_mods)
request_clarification(missing_slot, target_phrase)
flag_unavailable(raw_phrase)
```

## Layout

```
schemas.py      pydantic contracts: menu.json, task.json, trace.jsonl
cart.py         deterministic cart state machine + tool validation
grader.py       exact match, item/mod F1, TAP distance — pure code
validate.py     dataset invariants + audio stamping
regrade.py      traces → metrics, the single grading entrypoint
dataset/        frozen corpus: menus, 221 tasks, audio (SCENARIOS.md = spec)
scenarios/      corpus construction + report builders
adapters/       one file per system under test
traces/         committed run output for every leaderboard system
results/        merged board + full telemetry exports (html/md)
tests/          adversarial suites — run each as a plain script
deploy/         self-hosting recipes: vLLM on Akash, Kaggle notebooks
```

## Docs

- [AUDIT_REPORT.md](AUDIT_REPORT.md) — full analysis, autopsies, cost/latency
- [GRADING.md](GRADING.md) — metric definitions and edge-case semantics
- [dataset/SCENARIOS.md](dataset/SCENARIOS.md) — corpus design spec
- [results/counterbench-telemetry.md](results/counterbench-telemetry.md) —
  every measured data point, all 1,989 runs, agent-readable
