"""Build the Akash Console deployment body for a vLLM audio model server.

The Console API `data.service` shape silently drops command/args (probed live
against the API — manifest comes back with null command), so we use the
`data.sdl` path which preserves the full argv.

usage: build_sdl.py MODEL_ID VLLM_API_KEY HF_TOKEN  -> json body on stdout
"""
import json
import sys

model, vk, hf = sys.argv[1], sys.argv[2], sys.argv[3]

cmd = ["python3", "-m", "vllm.entrypoints.openai.api_server",
       "--model", model,
       "--api-key", vk,
       "--max-model-len", "8192",
       "--gpu-memory-utilization", "0.90",
       "--disable-log-requests"]
cmd_yaml = "[" + ", ".join(json.dumps(c) for c in cmd) + "]"

sdl = f"""version: "2.0"
services:
  vllm:
    image: vllm/vllm-openai:latest
    command: {cmd_yaml}
    env:
      - HF_TOKEN={hf}
      - VLLM_LOGGING_LEVEL=INFO
    expose:
      - port: 8000
        as: 8000
        to:
          - global: true
profiles:
  compute:
    vllm:
      resources:
        cpu:
          units: 8
        memory:
          size: 32Gi
        storage:
          - size: 60Gi
        gpu:
          units: 1
          attributes:
            vendor:
              nvidia:
  placement:
    akash:
      pricing:
        vllm:
          denom: uact
          amount: 100000
deployment:
  vllm:
    akash:
      profile: vllm
      count: 1"""

# runtimeLimitHours: auto-close safety valve — the lease dies even if we forget
print(json.dumps({"data": {"sdl": sdl, "runtimeLimitHours": 6}}))
