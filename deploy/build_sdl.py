"""Build the Akash Console deployment body for a vLLM audio model server.

The Console API `data.service` shape silently drops command/args (probed live
against the API — manifest comes back with null command), so we use the
`data.sdl` path which preserves the full argv.

usage: build_sdl.py MODEL_ID VLLM_API_KEY HF_TOKEN [TOOL_PARSER|auto] [GPU_MODELS_CSV]
  TOOL_PARSER  vllm tool-call parser; "auto" picks by model family
               (lfm -> qwen3_coder, everything else -> hermes)
  GPU_MODELS_CSV  e.g. "l40s,a6000,a40" pins nvidia models; empty = any nvidia
"""
import json
import sys

model, vk, hf = sys.argv[1], sys.argv[2], sys.argv[3]
tool_parser = sys.argv[4] if len(sys.argv) > 4 and sys.argv[4] != "auto" else None
gpu_models = sys.argv[5].split(",") if len(sys.argv) > 5 and sys.argv[5] else []

low = model.lower()
if tool_parser is None:
    tool_parser = "qwen3_coder" if "lfm" in low else "hermes"
needs_reasoning = "lfm" in low  # qwen2.5-omni doesn't emit think blocks

vllm_argv = " ".join(
    ["python3", "-m", "vllm.entrypoints.openai.api_server",
     "--model", model,
     "--api-key", vk,
     "--max-model-len", "8192",
     "--gpu-memory-utilization", "0.90",
     "--trust-remote-code",
     "--enable-auto-tool-choice",
     "--tool-call-parser", tool_parser] +
    (["--reasoning-parser", "qwen3"] if needs_reasoning else []) +
    ["--disable-log-requests"])

# supervision inversion: the log server must OUTLIVE vllm. if vllm is pid1
# (exec), its crash kills the container and wipes /tmp with the log — blind.
# instead: http.server + vllm as background children, plain `wait` (posix —
# `wait -n` is a bashism that crashes dash). vllm crash leaves container alive
# and appends the exit code to the log, so crashes are diagnosable remotely.
shell = ("python3 -m http.server 8001 --directory /tmp >/dev/null 2>&1 & "
         "(" + vllm_argv + " >/tmp/vllm.log 2>&1; "
         "echo VLLM-EXITED-rc-$? >>/tmp/vllm.log) & "
         "wait")
cmd = ["sh", "-c", shell]
cmd_yaml = "[" + ", ".join(json.dumps(c) for c in cmd) + "]"

hf_line = "\n      - HF_TOKEN=" + hf if hf and hf != "none" else ""

gpu_block = "          units: 1"
if gpu_models:
    gpu_block += "\n          attributes:\n            vendor:\n              nvidia:"
    for gm in gpu_models:
        gpu_block += "\n                - model: " + gm.strip()

sdl = f"""version: "2.0"
services:
  vllm:
    image: vllm/vllm-openai:latest
    command: {cmd_yaml}
    env:
      - VLLM_LOGGING_LEVEL=INFO{hf_line}
    expose:
      - port: 8000
        as: 8000
        to:
          - global: true
      - port: 8001
        as: 8001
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
{gpu_block}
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
