# Akash vLLM audio deployment

Self-hosted OpenAI-compatible audio-model serving for the CounterBench v2
open/edge roster — `LFM3-Audio-2B`, `Gemma 4 E4B`, `Qwen2.5-Omni-7B` —
benchmarked through `adapters/open_audio.py` without touching frozen tasks.

## Architecture

```
akash_run.sh up MODEL          adapters/open_audio.py
        │                               │
        ▼                               ▼
Console API  ──► vLLM pod on Akash GPU ──► /v1/chat/completions
managed wallet   (vllm/vllm-openai)        input_audio + 5-tool schema
        │                               │
        └──── lease status poll ────────┘
        │
        ▼
akash_run.sh down  (close deployment — billing stops immediately)
```

## Files

- `akash-vllm-audio.yaml` — SDL v2.0: one nvidia GPU (unpinned for bid
  liquidity; pin `rtx4090`/`l40s`/`a100` in the vendor block if needed),
  8cpu/32Gi/60Gi storage, port 8000 global. `MODEL_ID`/`VLLM_API_KEY`/
  `HF_TOKEN` are templated in by the runner at submit time.
- `akash_run.sh` — orchestrator: create deployment -> poll bids -> accept
  cheapest lease -> wait for `/v1/models` 200 -> print `--base-url`.
  `runtimeLimitHours: 6` auto-closes the deployment as a safety valve.
- `.akash_state.*` / `.vllm_api_key` — runtime state, gitignored.

## Usage

```bash
export AKASH_API_KEY=ac.sk.production...   # or in ../.env (already)
export HF_TOKEN=hf_...                     # only for gated models

deploy/akash_run.sh up liquidai/LFM3-Audio-2B
# ...wait for LIVE + base-url print (model load 5-15min on first pull)

# smoke test (5 clips):
python3 adapters/open_audio.py --base-url <printed>/v1 \
    --model liquidai/LFM3-Audio-2B --name lfm3-audio-2b \
    --api-key-env VLLM_API_KEY --gpu-hourly-usd <lease_rate> \
    --tasks h001-r0,h013-r1,h025-r2,h037-r3,h049-r4 --workers 2

# full sweeps then IMMEDIATELY:
deploy/akash_run.sh down
```

## Cost model

Billing is per-block escrow against the lease price — it runs whether or
not you send traffic. `--gpu-hourly-usd` in the adapter lower-bounds true
cost (inference wall-clock only, no idle time). For honest comparisons,
compute the lease's actual hourly rate from the bid price
(`uakt/block -> $/hr`) and pass it in; note idle time between clips is
NOT counted, so self-hosted `$/1k` is optimistic vs. a 24/7 lease.

## Teardown discipline

The lease bills continuously until closed. `runtimeLimitHours: 6` caps
the worst case, but always close explicitly after the sweep:
`deploy/akash_run.sh down`, then verify zero active deployments in the
console or `GET /v1/deployments`.
