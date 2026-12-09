# Barge GPU sweep pipeline

On-box sweep orchestration through [barge](https://github.com/) (Akash boxes,
HTTPS-443 only). Unlike `deploy/akash_run.sh` — which exposes vLLM through the
provider ingress and drives it from the local machine — barge's box agent owns
the ingress port, so the whole pipeline (vllm serve + adapter client) runs
INSIDE the box against localhost, and only traces come back.

## Shape

```
run_barge.sh up cb-x           rent: a100 pinned, $0.6/hr cap, 2h valve, persist 30Gi
run_barge.sh load cb-x         put cb-bundle.tgz + sweep_box.sh
run_barge.sh sweep cb-x MODEL PARSER [extra flags]
run_barge.sh wait cb-x         wait --get out/ --down  (billing stops when safe)
```

`sweep_box.sh` on the box: unpack -> vllm serve :8080 -> 10-clip smoke ->
parse_error gate (>30% aborts, evidence saved) -> full `--tasks all` sweep ->
everything copied to /w/out for `--get`.

## Hard-won Akash facts (probed 2026-12-08)

- `vendor: nvidia: []` (empty model list) matches ZERO providers, even at
  absurd price ceilings. Always pin explicit models (`--gpu a100`).
- rtx3090/4090/5090/l40s/a6000 supply is volatile — zero bids in 90s windows
  today; a100 was the only supply (~1030 uact/block ~ $0.6/hr).
- The Console API now REQUIRES the vendor attributes block on gpu resources —
  the old unconstrained shape fails validation.
- `--persist` did not block the a100 provider despite docs warning.

## Bundle

`/tmp/cb-bundle.tgz` — rebuild with:

```bash
rm -rf /tmp/cbbundle && mkdir -p /tmp/cbbundle/cb
cp -r adapters cart.py schemas.py /tmp/cbbundle/cb/
mkdir -p /tmp/cbbundle/cb/dataset
cp -r dataset/tasks dataset/menus /tmp/cbbundle/cb/dataset/
cp dataset/fill_scripts.json dataset/hard_scripts.json /tmp/cbbundle/cb/dataset/
find /tmp/cbbundle -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null
(cd /tmp/cbbundle && tar czf /tmp/cb-bundle.tgz cb)
```
