#!/usr/bin/env bash
# Zero-click Kaggle driver — needs ~/.kaggle/kaggle.json (username+key from
# kaggle.com/settings -> Create New Token).
#
#   deploy/kaggle/run_kaggle.sh push     # upload dataset + push kernel
#   deploy/kaggle/run_kaggle.sh status   # poll kernel run
#   deploy/kaggle/run_kaggle.sh pull     # download traces when complete
set -euo pipefail
cd "$(dirname "$0")/../.."

SLUG_DATA="${KAGGLE_USERNAME:-$(python3 -c "import json; print(json.load(open('$HOME/.kaggle/kaggle.json'))['username'])" 2>/dev/null)}/counterbench-v2-qwen"
SLUG_DATA="counterbench-v2-qwen"
USER_NAME=$(python3 -c "import json; print(json.load(open('$HOME/.kaggle/kaggle.json'))['username'])" 2>/dev/null || echo "")
[ -n "$USER_NAME" ] || { echo "no ~/.kaggle/kaggle.json — get one at kaggle.com/settings"; exit 1; }
which kaggle >/dev/null || pip install -q kaggle

case "${1:-}" in
  push)
    # 1. dataset upload (idempotent — creates or versions)
    mkdir -p /tmp/kaggle-dataset
    cp /tmp/counterbench-v2-qwen.zip /tmp/kaggle-dataset/ 2>/dev/null || {
      echo "bundle missing — run the bundle step first"; exit 1; }
    cat > /tmp/kaggle-dataset/dataset-metadata.json <<META
{"title": "counterbench-v2-qwen", "id": "$USER_NAME/counterbench-v2-qwen", "licenses": [{"name": "other"}]}
META
    if kaggle datasets status "$USER_NAME/counterbench-v2-qwen" 2>/dev/null; then
      (cd /tmp/kaggle-dataset && kaggle datasets version -m "bundle refresh" --dir-mode zip .) || \
      (cd /tmp/kaggle-dataset && kaggle datasets version -m "bundle refresh" .)
    else
      kaggle datasets create -p /tmp/kaggle-dataset
    fi

    # 2. kernel push
    mkdir -p /tmp/kaggle-kernel
    cp deploy/kaggle/qwen_omni_sweep.ipynb /tmp/kaggle-kernel/
    cat > /tmp/kaggle-kernel/kernel-metadata.json <<META
{"id": "$USER_NAME/qwen-omni-sweep", "title": "qwen-omni-sweep",
 "code_file": "qwen_omni_sweep.ipynb", "language": "python",
 "kernel_type": "notebook", "is_private": true,
 "enable_gpu": true, "enable_tpu": false, "enable_internet": true,
 "dataset_sources": ["$USER_NAME/counterbench-v2-qwen"],
 "competition_sources": [], "kernel_sources": [],
 "category_ids": []}
META
    kaggle kernels push -p /tmp/kaggle-kernel
    echo "pushed — poll with: deploy/kaggle/run_kaggle.sh status"
    ;;
  status)
    kaggle kernels status "$USER_NAME/qwen-omni-sweep"
    ;;
  pull)
    kaggle kernels output "$USER_NAME/qwen-omni-sweep" -p /tmp/kaggle-out
    ls -la /tmp/kaggle-out
    echo "unzip /tmp/kaggle-out/traces-qwen.zip into the repo, then regrade"
    ;;
  *) echo "usage: run_kaggle.sh push|status|pull"; exit 1;;
esac
