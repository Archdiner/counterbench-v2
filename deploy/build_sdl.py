"""Build the Akash Console deployment body for a vLLM audio model server.

The Console API `data.service` shape silently drops command/args (probed live
against the API — manifest comes back with null command), so we use the
`data.sdl` path which preserves the full argv.

usage: build_sdl.py MODEL_ID VLLM_API_KEY HF_TOKEN  -> json body on stdout
"""
import json
import sys

model, vk, hf = sys.argv[1], sys.argv[2], sys.argv[3]

vllm_argv = " ".join([
    "python3", "-m", "vllm.entrypoints.openai.api_server",
    "--model", model,
    "--api-key", vk,
    "--max-model-len", "8192",
    "--gpu-memory-utilization", "0.90",
    "--trust-remote-code",
    "--enable-auto-tool-choice",
    "--tool-call-parser", "qwen3_coder",
    "--reasoning-parser", "qwen3",
    "--disable-log-requests"])
# no `wait -n` — sh is dash on debian and `wait -n` is a bashism that crashes
# the wrapper instantly. instead: background the log server, then exec vllm so
# it replaces the shell; the redirect survives exec.
# supervision inversion: the log server must OUTLIVE vllm. if vllm is pid1
# (exec), its crash kills the container and wipes /tmp with the log — blind.
# instead: http.server + vllm as background children, plain `wait` (posix —
# `wait -n` is a bashism that crashes dash). vllm crash leaves container alive
# and appends the exit code to the log, so crashes are diagnosable remotely.
shell = ("python3 -m http.server 8001 --directory /tmp >/dev/null 2>&1 & "
         "(" + vllm_argv + " >/tmp/vllm.log 2>&1; "
         "echo \"VLLM EXITED rc=$?\" >>/tmp/vllm.log) & "
         "wait")
cmd = ["sh", "-c", shell]
cmd_yaml = "[" + ", ".join(json.dumps(c) for c in cmd) + "]"
hf_line = "\n      - HF_TOKEN=" + hf if hf and hf != "none" else ""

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
