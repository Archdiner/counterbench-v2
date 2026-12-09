#!/bin/bash
# On-box orchestrator: vllm serve -> smoke gate -> full sweep.
# Env: MODEL_ID, TOOL_PARSER, GPU_MEM_UTIL (default 0.92), EXTRA_VLLM_FLAGS
set -u
cd /w
echo "=== sweep_box boot $(date -u) model=$MODEL_ID parser=$TOOL_PARSER ==="
python3 -c "import openai, pydantic" 2>/dev/null || pip install -q openai pydantic
mkdir -p /w/hf
export HF_HOME=/w/hf
if [ ! -d /w/cb/dataset/tasks ]; then
  echo "--- unpacking bundle ---"
  rm -rf /w/cb && tar xzf /w/cb-bundle.tgz -C /w
fi
cd /w/cb
pkill -f "vllm.entrypoints" 2>/dev/null; sleep 2
echo "--- starting vllm ---"
nohup python3 -m vllm.entrypoints.openai.api_server \
  --model "$MODEL_ID" \
  --enable-auto-tool-choice --tool-call-parser "$TOOL_PARSER" \
  --max-model-len 8192 \
  --gpu-memory-utilization "${GPU_MEM_UTIL:-0.92}" \
  --port 8080 \
  ${EXTRA_VLLM_FLAGS:-} > /w/vllm.log 2>&1 &
VLLM_PID=$!
echo "vllm pid $VLLM_PID"
ok=0
for i in $(seq 1 240); do
  if ! kill -0 $VLLM_PID 2>/dev/null; then
    echo "FATAL: vllm died; log tail:"; tail -40 /w/vllm.log; exit 1
  fi
  code=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8080/v1/models 2>/dev/null)
  if [ "$code" = "200" ]; then ok=1; echo "vllm healthy after ~$((i*10))s"; break; fi
  sleep 10
done
if [ "$ok" != 1 ]; then echo "FATAL: vllm never healthy; log tail:"; tail -40 /w/vllm.log; exit 1; fi

echo "--- smoke: 10 clips ---"
FB=""
if [ "${FALLBACK:-0}" = "1" ]; then FB="--text-tool-fallback"; fi
python3 adapters/open_audio.py --base-url http://localhost:8080/v1 \
  --model "$MODEL_ID" --name smoke \
  --tasks f001-r0,f002-r0,f003-r0,f004-r0,f005-r0,h001-r0,h013-r1,h025-r2,h037-r3,h049-r4 \
  --workers 4 --out /w/smoke_traces $FB 2>&1 | tail -4

STATS=$(python3 - <<'PYEOF'
import json, glob
pe = tot = files = 0
for f in glob.glob('/w/smoke_traces/*/*.jsonl'):
    files += 1
    for line in open(f):
        try: ev = json.loads(line)
        except Exception: continue
        if 'outcome_type' in ev:
            tot += 1
            if ev['outcome_type'] == 'parse_error': pe += 1
print(f"{pe} {tot} {files}")
PYEOF
)
set -- $STATS; PE=$1; TOT=$2; FILES=$3
echo "smoke: files=$FILES events=$TOT parse_errors=$PE"
SLUG=$(echo "$MODEL_ID" | tr '/ ' '-')
mkdir -p /w/out
cp -r /w/smoke_traces "/w/out/smoke-$SLUG" 2>/dev/null
cp /w/vllm.log "/w/out/vllm-boot-$SLUG.log" 2>/dev/null

if [ "$FILES" -lt 8 ] || [ "$TOT" -eq 0 ] || [ "$PE" -gt $(( (TOT*3+9)/10 )) ]; then
  echo "SMOKE GATE FAIL (parse_errors >30% or missing traces) — skipping full sweep"
  echo "gate evidence copied to /w/out"
  kill $VLLM_PID 2>/dev/null
  exit 2
fi

echo "--- SMOKE PASS: full sweep (all tasks) ---"
python3 adapters/open_audio.py --base-url http://localhost:8080/v1 \
  --model "$MODEL_ID" --name "${SHORT_NAME:-$SLUG}" \
  --tasks all --workers 4 --out /w/full_traces $FB 2>&1 | tail -4
cp -r /w/full_traces "/w/out/full-$SLUG"
cp /w/vllm.log "/w/out/vllm-full-$SLUG.log" 2>/dev/null
# weights eviction: 3 models x 10-16GB does not fit the 30Gi /w volume. after
# traces are safely copied, drop this model's HF cache so the next fits.
kill $VLLM_PID 2>/dev/null; sleep 5; kill -9 $VLLM_PID 2>/dev/null
rm -rf /w/hf/hub 2>/dev/null  # blobs orphan outside model dirs; nuke whole cache
echo "SWEEP DONE $(date -u)"
