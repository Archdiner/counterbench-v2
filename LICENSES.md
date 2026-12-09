# Licenses

CounterBench v2 is a composite artifact. Each component carries its own license.

## Code, task definitions, menus, grading harness

MIT License. Copyright (c) 2026 Syed Asad Rizvi. See `LICENSE`.

## What this repository does and does not contain

The repo ships clean speech (R0 clips and masters, pure TTS) and deterministic
mixing recipes. It does not redistribute any noise-bed audio or any mixed
clip that embeds restricted or unconsented audio. Mixed clips for regimes
R1-R4 are regenerated locally; recipes and seeds reproduce them
byte-identically.

```
python3 scenarios/pull_beds.py     # fetch beds to your machine (sha256-pinned)
python3 degrade.py                 # re-render masters x R1..R4 deterministically
```

Fetching accepts each upstream license on your own machine. The mixed outputs
never leave your machine unless you choose to distribute them under the terms
below.

## Synthesized speech (dataset/masters, R0 task clips)

Generated with ElevenLabs TTS under a paid subscription granting commercial
usage rights to generated audio. Voice design: `dataset/VOICES.md`.

## Noise beds

| bed | regimes | source | license | distribution |
|---|---|---|---|---|
| wham_pool/* | R1 | WHAM!, Wichern et al. 2019 | CC BY-NC 4.0 | fetched, never redistributed; non-commercial use only |
| demand_pcafeter | R2 | DEMAND, Thiemann/Ito/Vincent ICA 2013, doi:10.5281/zenodo.1227121 | CC BY-SA 3.0 | fetched, never redistributed; derivatives are share-alike |
| demand_presto | R4 | DEMAND, same source | CC BY-SA 3.0 | fetched, never redistributed; derivatives are share-alike |
| demand_dkitchen | unused in v2.0 beds | DEMAND, same source | CC BY-SA 3.0 | fetched, never redistributed |
| talker_pool | R3 | withdrawn | see below | removed from the repository |

## R3 crosstalk beds: withdrawn

v2.0 R3 clips were mixed over bystander speech extracted from v1 counter
recordings. Those speakers did not consent to redistribution, so neither the
pool nor the mixed R3 audio ships in this repository. Published v2.0 scores
remain valid as a historical record. For regeneration and future work, R3
crosstalk beds must be rebuilt from a consented CC0 or CC-BY speech source
(for example MUSAN speech, CC BY 4.0) before the R3 clips can be regenerated;
this is scheduled for v2.1. `degrade.py` recipes for R1, R2 and R4 regenerate
today; R3 renders will fail until the replacement pool lands.

Because WHAM is non-commercial, any mixed R1 audio you regenerate inherits a
non-commercial constraint. Because DEMAND is share-alike, mixed R2/R4 audio
you regenerate may only be redistributed under CC BY-SA 3.0. The benchmark's
scoring artifacts (traces, rows, reports) contain no audio and carry no such
restriction.

## Benchmark results and traces

Run traces, telemetry exports, and reports are released under CC BY 4.0.
Attribution: Syed Asad Rizvi, 2026.
