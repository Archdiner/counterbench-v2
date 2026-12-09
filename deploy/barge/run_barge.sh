#!/bin/bash
# Drive a full model sweep on a barge GPU box.
# usage: run_barge.sh sweep <boxname> <model_id> <parser> [extra_vllm_flags]
#        run_barge.sh status <boxname>
#        run_barge.sh down <boxname>
# Requires AKASH_API_KEY in env. Box caps: --max-usd-hr 0.6 --hours 2.
set -u
cd "$(dirname "$0")"

CMD=${1:-}; BOX=${2:-}; MODEL=${3:-}; PARSER=${4:-}; EXTRA=${5:-}
BUNDLE=/tmp/cb-bundle.tgz
IMG=vllm/vllm-openai:v0.35.0

case "$CMD" in
up)
  [ -n "$BOX" ] || { echo "need boxname"; exit 1; }
  barge up "$BOX" --gpu rtx4090,rtx3090,rtx5090,l40s,a6000 --max-usd-hr 0.6 --hours 2 \
    --mem 32Gi --disk 50Gi --persist 30Gi --image "$IMG" --cpu 6
  ;;
load)
  barge put "$BOX" "$BUNDLE"
  barge put "$BOX" sweep_box.sh
  ;;
sweep)
  [ -n "$MODEL" ] || { echo "need model"; exit 1; }
  export MODEL_ID="$MODEL" TOOL_PARSER="$PARSER"
  barge exec "$BOX" sweep --resume \
    "MODEL_ID='$MODEL' TOOL_PARSER='$PARSER' EXTRA_VLLM_FLAGS='$EXTRA' bash /w/sweep_box.sh"
  ;;
wait)
  mkdir -p "/tmp/barge-out/$BOX"
  barge wait "$BOX" sweep --every 120 --get "out/:/tmp/barge-out/$BOX" --down
  ;;
status)
  barge jobs "$BOX" 2>&1; barge cost "$BOX" 2>&1 | tail -2
  ;;
logs)
  barge logs "$BOX" sweep --tail "${3:-4000}"
  ;;
down)
  barge down "$BOX"
  ;;
*)
  echo "usage: run_barge.sh up|load|sweep|wait|status|logs|down ..."; exit 1;;
esac
