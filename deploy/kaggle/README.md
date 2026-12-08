# Kaggle/Colab path — Qwen2.5-Omni-7B sweep, zero cloud spend

## What's here

```
qwen_omni_sweep.ipynb   5-cell notebook: unpack -> serve 2xT4 fp16 ->
                        10-clip smoke -> full 221 sweep -> zip traces
run_kaggle.sh           CLI driver: push | status | pull
/tmp/counterbench-v2-qwen.zip   80MB bundle (wavs + harness code)
```

## Path A — zero-click (needs `~/.kaggle/kaggle.json`)

```
kaggle.com/settings -> Create New Token -> save as ~/.kaggle/kaggle.json
deploy/kaggle/run_kaggle.sh push      # uploads dataset + starts kernel
deploy/kaggle/run_kaggle.sh status    # poll (ETA ~1-1.5h total)
deploy/kaggle/run_kaggle.sh pull      # fetches traces-qwen.zip
```

## Path B — manual, ~10 clicks

```
1. kaggle.com/datasets -> New Dataset -> upload /tmp/counterbench-v2-qwen.zip
   (title it counterbench-v2-qwen)
2. kaggle.com/code -> New Notebook -> import deploy/kaggle/qwen_omni_sweep.ipynb
3. settings panel: accelerator = GPU T4 x2, internet = ON,
   add data -> your counterbench-v2-qwen dataset
4. Run All. wait ~1h. download traces-qwen.zip from the output pane.
```

## After either path

```
mkdir -p traces/openaudio-qwen25-omni-7b
unzip -o traces-qwen.zip -d traces/openaudio-qwen25-omni-7b/
python3 regrade.py traces/openaudio-qwen25-omni-7b
```

## Serving config embedded in the notebook (T4-specific)

```
--tensor-parallel-size 2   spread 7B fp16 (~15GB) across 2x16GB
--dtype float16            Turing has no bf16 hardware
--enforce-eager            cudagraphs flaky on T4 multimodal; honest speed cost
--tool-call-parser hermes  qwen2.5 emits hermes-style <tool_call>{json}
vllm==0.10.2 pinned        mature omni support, pre-dates aggressive
                           pre-Ampere deprecation
```
