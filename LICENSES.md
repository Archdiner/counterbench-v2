# Licenses

CounterBench v2 is a composite artifact. Each component carries its own license.

## Code, task definitions, menus, grading harness

MIT License. Copyright (c) 2025 CounterBench authors.

Permission is hereby granted, free of charge, to any person obtaining a copy of
this software and associated documentation files (the "Software"), to deal in
the Software without restriction, including without limitation the rights to
use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of
the Software, and to permit persons to whom the Software is furnished to do so,
subject to the following conditions: the above copyright notice and this
permission notice shall be included in all copies or substantial portions of
the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.

## Synthesized speech clips (dataset/tasks/*/clip.wav)

Generated with ElevenLabs TTS under a paid subscription granting commercial
usage rights to generated audio. Clips are fixed-input, frozen-output
artifacts; redistribution within this benchmark is permitted. Voice design
details: `dataset/VOICES.md`.

## Noise beds

| bed | source | license | redistribution |
|---|---|---|---|
| bed_cafe_r1, bed_floor_r2, bed_talker_r3, talker_pool/* | CounterBench v1 counter recordings (self-recorded, Ithaca NY) | project-internal, committed | yes |
| demand_pcafeter, demand_presto, demand_dkitchen | DEMAND, Thiemann/Ito/Vincent ICA 2013, doi:10.5281/zenodo.1227121 | CC BY-SA 3.0 | not redistributed; fetched locally by `scenarios/pull_beds.py` |
| wham_pool/* | WHAM!, Wichern et al. 2019 | CC BY-NC 4.0 | not redistributed; fetched locally, non-commercial only |

Rendered R1/R2/R4 clips embed bed audio. Recipes and seeds regenerate them
byte-identically; a redistribution-free publication path is to ship recipes
rather than mixed WAVs for those cells. Full detail:
`dataset/noise_beds/LICENSES.md`.

## Benchmark results and traces

Run traces, telemetry exports and reports are released under CC BY 4.0.
Attribution: "CounterBench v2 authors, 2025".
