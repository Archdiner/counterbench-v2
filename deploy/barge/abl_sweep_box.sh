#!/bin/bash
# Tier 2 ablation on-box orchestrator. One model per invocation:
#   MODEL_ID=... PARSER=... JOBS="contract:tasks contract:tasks ..." bash abl_sweep_box.sh
# Each job runs open_audio with --contract against shared vllm; traces land in
# /w/abl-out/<sysid>::<contract>/ for post-scoring ingestion locally.
set -u
cd /w
echo "=== abl boot $(date -u) model=$MODEL_ID jobs=$JOBS ==="
python3 -c "import openai, pydantic" 2>/dev/null || pip install -q openai pydantic
mkdir -p /w/hf
export HF_HOME=/w/hf
if [ ! -d /w/cb/dataset/tasks ]; then
  rm -rf /w/cb && tar xzf /w/cb-bundle.tgz -C /w
fi
cd /w/cb
pkill -f "vllm.entrypoints" 2>/dev/null; sleep 2
nohup python3 -m vllm.entrypoints.openai.api_server \
  --model "$MODEL_ID" \
  --enable-auto-tool-choice --tool-call-parser "$PARSER" \
  --max-model-len 8192 \
  --gpu-memory-utilization "${GPU_MEM_UTIL:-0.92}" \
  --port 8080 \
  ${EXTRA_VLLM_FLAGS:-} > /w/vllm-$SHORT_NAME.log 2>&1 &
VLLM_PID=$!
ok=0
for i in $(seq 1 240); do
  if ! kill -0 $VLLM_PID 2>/dev/null; then echo "FATAL vllm died"; tail -30 /w/vllm-$SHORT_NAME.log; exit 1; fi
  code=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8080/v1/models 2>/dev/null)
  if [ "$code" = "200" ]; then ok=1; echo "vllm healthy ~$((i*10))s"; break; fi
  sleep 10
done
[ "$ok" = 1 ] || { echo "FATAL vllm never healthy"; tail -30 /w/vllm-$SHORT_NAME.log; exit 1; }

FB=""
if [ "${FALLBACK:-0}" = "1" ]; then FB="--text-tool-fallback"; fi
mkdir -p /w/abl-out
for job in $JOBS; do
  contract="${job%%:*}"; tasks="${job#*:}"
  echo "--- job: $contract tasks=${tasks:0:60}..."
  python3 adapters/open_audio.py --base-url http://localhost:8080/v1 \
    --model "$MODEL_ID" --name "$SHORT_NAME" \
    --tasks "$tasks" --workers 4 --out /w/abl-out \
    --contract "$contract" $FB 2>&1 | tail -2
done
cp /w/vllm-$SHORT_NAME.log /w/abl-out/ 2>/dev/null
kill $VLLM_PID 2>/dev/null; sleep 4; kill -9 $VLLM_PID 2>/dev/null
rm -rf /w/hf/hub 2>/dev/null
echo "ABL MODEL DONE $(date -u)"
