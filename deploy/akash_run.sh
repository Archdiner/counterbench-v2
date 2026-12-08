#!/usr/bin/env bash
# CounterBench v2 — Akash Console API orchestrator for vLLM audio deployments.
#
#   deploy/akash_run.sh up      MODEL_ID HF_MODELREPO   # create+bid+lease+wait
#   deploy/akash_run.sh status                          # lease/service status
#   deploy/akash_run.sh down                            # close deployment NOW
#
# Examples:
#   deploy/akash_run.sh up liquidai/LFM3-Audio-2B
#   deploy/akash_run.sh up google/gemma-4-e4b-it     # (verify exact HF repo)
#   deploy/akash_run.sh up Qwen/Qwen2.5-Omni-7B
#
# Env: AKASH_API_KEY (ac.sk.production.*, in .env or exported)
#      HF_TOKEN optional (gated models only)
# Prints the --base-url for adapters/open_audio.py when live.
set -euo pipefail
cd "$(dirname "$0")/.."

API="https://console-api.akash.network/v1"
KEY="${AKASH_API_KEY:-}"
if [ -z "$KEY" ] && [ -f .env ]; then
  KEY=$(grep '^AKASH_API_KEY=' .env | cut -d= -f2-)
fi
[ -n "$KEY" ] || { echo "no AKASH_API_KEY in env or .env"; exit 1; }
HFT="${HF_TOKEN:-}"
if [ -z "$HFT" ] && [ -f .env ]; then
  HFT=$(grep '^HF_TOKEN=' .env | cut -d= -f2- || true)
fi
STATE=deploy/.akash_state
mkdir -p deploy

api() { # method path [body]
  local m="$1" p="$2" b="${3:-}"
  if [ -n "$b" ]; then
    curl -fsS -X "$m" "$API$p" -H "x-api-key: $KEY" -H "Content-Type: application/json" -d "$b"
  else
    curl -fsS -X "$m" "$API$p" -H "x-api-key: $KEY"
  fi
}

cmd_up() {
  local model="${1:?usage: akash_run.sh up <hf-model-id>}"
  local vllm_key
  if [ -f deploy/.vllm_api_key ]; then
    vllm_key=$(cat deploy/.vllm_api_key)
  else
    vllm_key=$(python3 -c "import secrets; print('vk-'+secrets.token_hex(16))")
    echo "$vllm_key" > deploy/.vllm_api_key
  fi
  chmod 600 deploy/.vllm_api_key

  # build SDL body — service-shape silently drops command/args (probed live); SDL preserves them
  echo "==> creating deployment for $model"
  local body resp dseq
  body=$(python3 deploy/build_sdl.py "$model" "$vllm_key" "${HFT:-none}" "${TOOL_PARSER:-auto}" "${GPU_MODELS:-}")
  resp=$(api POST /deployments "$body") || {
    echo "deployment create failed — response:"; echo "$resp" | head -c 500; exit 1; }
  dseq=$(echo "$resp" | python3 -c "import json,sys; print(json.load(sys.stdin)['data']['dseq'])")
  echo "$dseq" > "$STATE.dseq"
  echo "    dseq=$dseq"

  echo "==> polling bids (up to 3min)"
  local bid="" i
  for i in $(seq 1 36); do
    sleep 5
    bid=$(api GET "/bids?dseq=$dseq" | python3 -c "
import json,sys
d = json.load(sys.stdin).get('data') or []
if not d: sys.exit(0)
# cheapest open bid
d = [b for b in d if b['bid']['state']=='open'] or d
b = sorted(d, key=lambda x: float(x['bid']['price']['amount']))[0]
bid_id = b['bid']['id']
print(json.dumps({'dseq': str(bid_id['dseq']), 'gseq': bid_id['gseq'],
                  'oseq': bid_id['oseq'], 'provider': bid_id['provider'],
                  'price': b['bid']['price']['amount']}))
")
    [ -n "$bid" ] && break
  done
  [ -n "$bid" ] || { echo "no bids after 3min — run: akash_run.sh down"; exit 1; }
  local price
  price=$(echo "$bid" | python3 -c "import json,sys; print(json.load(sys.stdin)['price'])")
  echo "    accepting cheapest bid (price $price uakt/block)"

  echo "$bid" | python3 -c "
import json, sys
b = json.load(sys.stdin)
print(json.dumps({'leases': [{'dseq': b['dseq'], 'gseq': b['gseq'], 'oseq': b['oseq'], 'provider': b['provider']}]}))" > /tmp/akash_lease_body.json
  api POST /leases "$(cat /tmp/akash_lease_body.json)" > /dev/null
  echo "$bid" > "$STATE.lease"

  echo "==> waiting for service URI + /v1/models (model load can take 5-15min)"
  local hostport="" tries=0
  while [ $tries -lt 120 ]; do
    sleep 10; tries=$((tries+1))
    local status
    status=$(api GET "/deployments/$dseq" 2>/dev/null | python3 -c "
import json,sys
try:
    d = json.load(sys.stdin)['data']
    leases = d.get('leases') or []
    if not leases: sys.exit(0)
    st = leases[0].get('status') or {}
    fp = st.get('forwarded_ports') or {}
    for svc, entries in fp.items():
        for e in entries:
            print(f\"{e.get('host','')}:{e.get('externalPort','')}\")
            sys.exit(0)
    uris = (st.get('services') or {}).get('vllm', {}).get('uris') or []
    if uris: print(uris[0])
except Exception: pass
" 2>/dev/null || true)
    if [ -n "$status" ]; then
      hostport="$status"
      # probe the OpenAI endpoint
      local scheme_host="$hostport"
      [[ "$hostport" != http* ]] && scheme_host="http://$hostport"
      if curl -fsS -m 8 -o /dev/null -w "%{http_code}" "$scheme_host/v1/models" -H "Authorization: Bearer $vllm_key" 2>/dev/null | grep -q 200; then
        echo ""
        echo "==> LIVE: $scheme_host"
        echo "$scheme_host" > "$STATE.baseurl"
        echo ""
        echo "run the sweep:"
        echo "  python3 adapters/open_audio.py --base-url $scheme_host/v1 \\"
        echo "      --model $model --name $(echo $model | tr '/' '-' | tr 'A-Z' 'a-z') \\"
        echo "      --api-key-env VLLM_API_KEY --tasks all --workers 4"
        echo ""
        echo "(add VLLM_API_KEY=$vllm_key to .env — already written to deploy/.vllm_api_key)"
        echo "teardown: deploy/akash_run.sh down"
        return 0
      fi
      echo "    uri up ($hostport), model still loading... (${tries}0s elapsed)" | head -1
    fi
  done
  echo "timed out waiting for /v1/models — check: akash_run.sh status; teardown: akash_run.sh down"
  exit 1
}

cmd_status() {
  local dseq
  dseq=$(cat "$STATE.dseq" 2>/dev/null) || { echo "no deployment state"; exit 1; }
  api GET "/deployments/$dseq" | python3 -m json.tool | head -60
}

cmd_down() {
  local dseq
  dseq=$(cat "$STATE.dseq" 2>/dev/null) || { echo "no deployment state — nothing to close"; exit 0; }
  echo "==> closing deployment $dseq (stops billing immediately)"
  api DELETE "/deployments/$dseq" > /dev/null 2>&1 || echo "    (delete returned non-2xx — verify in console)"
  rm -f "$STATE.dseq" "$STATE.lease" "$STATE.baseurl"
  echo "    closed. verify zero active: curl -s $API/deployments -H 'x-api-key: \$AKASH_API_KEY'"
}

case "${1:-}" in
  up) shift; cmd_up "$@" ;;
  status) cmd_status ;;
  down) cmd_down ;;
  *) echo "usage: akash_run.sh up <hf-model> | status | down"; exit 1 ;;
esac
