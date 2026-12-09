# Noise bed licenses and attribution

Nothing in this directory is redistributed in the repository. External beds
are fetched locally by `python3 scenarios/pull_beds.py` (HTTP-range
extraction, sha256-pinned in `manifest.json`) and are `.gitignore`d; you
accept each upstream license on your own machine when you fetch.

| bed | source | license | terms |
|---|---|---|---|
| demand_pcafeter, demand_presto, demand_dkitchen | DEMAND, Thiemann/Ito/Vincent ICA 2013, doi:10.5281/zenodo.1227121 | CC BY-SA 3.0 | derivatives share-alike |
| wham_pool/* | WHAM!, Wichern et al. 2019 | CC BY-NC 4.0 | non-commercial only |
| talker_pool (R3 crosstalk) | withdrawn: unconsented bystander speech | none | removed; replace with CC0/CC-BY speech (e.g. MUSAN) in v2.1 |
| bed_cafe_r1, bed_floor_r2, bed_talker_r3 | legacy v1 beds | withdrawn alongside talker sources | removed |

Rendered clips necessarily embed bed audio; recipes plus seeds regenerate
them byte-identically, so the redistribution-free publication path is to
ship recipes rather than mixed WAVs. R1/R2/R4 regenerate today with
`pull_beds.py` + `degrade.py`; R3 cannot regenerate until the crosstalk
pool is rebuilt from consented sources.
