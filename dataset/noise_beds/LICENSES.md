# Noise bed licenses & attribution

**Nothing in this directory is redistributed in the repo except the
project-internal v1-tape slices.** External beds are fetched locally by
`python3 scenarios/pull_beds.py` (HTTP-range extraction, sha256-pinned in
`manifest.json`) and are `.gitignore`d — you accept each upstream license
on your own machine when you fetch.

| bed | source | license | commercial use |
|---|---|---|---|
| bed_cafe_r1, bed_floor_r2, bed_talker_r3, talker_pool/* | v1 CounterBench Ithaca counter recordings (self-recorded) | project-internal | ✓ committed |
| demand_pcafeter, demand_presto, demand_dkitchen | DEMAND — Thiemann, Ito, Vincent, ICA 2013, doi:10.5281/zenodo.1227121 | **CC BY-SA 3.0** | share-alike friction — fetched, not redistributed |
| wham_pool/* | WHAM! noise dataset — Wichern et al. 2019, intelligible speech removed by authors | **CC BY-NC 4.0** | ✗ non-commercial — fetched, not redistributed |

Notes:

- `demand_dkitchen` is a DOMESTIC kitchen (sink, fridge, dishes), not a
  commercial grill floor. It is used for R2 because 0–5 dB SNR is harsh
  regardless of venue; treat it as "loud indoor work noise", not literal
  restaurant floor. Pair or replace with PCAFETER/STRAFFIC or real SMPL
  floor slices if strict venue realism matters for a published split.
- WHAM! being non-commercial is the reason R1 babble never ships inside
  the repo. If a fully friction-free published corpus is needed, swap R1
  to a CC0/CC-BY babble source (e.g. MUSAN noise, CC BY 4.0) before release.
- Rendered clips necessarily embed bed audio; recipes + seeds regenerate
  them byte-identically, so a redistribution-free publication path is to
  ship recipes rather than mixed WAVs for the R1/R2/R4 cells.
