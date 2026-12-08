# CounterBench v2 — Audit Report

Generated: hardening/calibration/self-audit pass, commits `ba61f2a..b209e61`.
Every number below is reproducible from committed artifacts — the exact
command is quoted next to each table.

## 1. Verdict & verification log

**Verdict: READY FOR FULL CORPUS** — with two human decisions (§8):
R4 needs an additive-noise decision, and spine masters are still
single-provider TTS (fixture-tagged, so they can never leak into
published numbers either way).

```
git log (this pass):
b209e61 Phase 4+5: live 50-cell calibration sweep + wild tape inventory
da59875 Phase 3: real noise beds + deterministic degradation + 50-cell spine
42c7be8 Phase 2: adversarial anti-gaming suite
9c1066e Phase 1: close metric, schema, and hygiene loopholes
```

Full suite run after every phase commit, final state:

```
$ python3 tests/test_adversarial.py   → 7/7 adversarial checks pass
$ python3 tests/test_cart.py          → 11/11 cart cases pass
$ python3 tests/test_degrade.py       → 5/5 degrade checks pass
$ python3 tests/test_grader.py        → 19/19 grader cases pass
$ python3 tests/test_regrade.py       → 8/8 regrade checks pass
$ python3 tests/test_validate.py      → 10/10 validator cases pass
$ python3 validate.py dataset/        → all invariants hold (53 tasks, 2 menus)
                                        60 checks + dataset invariants, zero failures
```

## 2. v1 post-mortem regression matrix

| v1 failure | v2 mechanism | proof (verify yourself) |
|---|---|---|
| **construct mismatch** — 2-way tape scored as if monologue | v2 contract is `(initial_state, uninterrupted clip, menu) → tool_calls`; wild scan cuts strictly pre-cashier and never invents gold | `dataset/SCENARIOS.md` §1-2; `dataset/wild_candidates.json` (`needs_human_label: true` everywhere) |
| **grader drift / conflated severity** | GRADING.md locked; exact vs item/mod F1 vs tap_distance vs wasted_mutations are separate axes; rule change requires test+doc in same commit | `GRADING.md` header; `tests/test_grader.py` 19 cases incl. disjoint-mod div-zero, empty-gold nulls |
| **harness confounds** — mixed prompts/stateful shoehorns | one uniform 5-tool contract for every system; off-menu adds are schema errors, never silent mutations | `cart.py` `apply()`; `tests/test_adversarial.py` `invalid_sku_only` |
| **missing raw telemetry** | every event logged once with `t_emit_ms`/`audio_cursor_ms`/`state_after`; latency/phantom/wasted/cop-out/guessing all derived post-hoc | `traces/inkling-batch/*.jsonl` (90 committed raw traces); `regrade.py` is the only metric path |
| **uncalibrated audio boundaries** | `speech_end_ms` VAD-stamped on clean masters BEFORE degradation, uniform 1.0 s tail, noise spans tail | `validate.py` invariant 4; `tests/test_degrade.py` "noise spans the tail" |
| **underpowered / correlated splits** | paired spine (10 scripts × R0..R4, same utterance across regimes → McNemar-able) + independent-fill design; null-F1 and origin pooling bans kill quiet inflation | `dataset/SCENARIOS.md` §4-6; `regrade.py` `system@origin` board keys + `[CALIBRATION FIXTURES INCLUDED]` banner |

## 3. Adversarial anti-gaming proof

`python3 tests/test_adversarial.py` — six dummy systems through the real
`cart.py → trace.jsonl → regrade.py` pipeline (no mocks of the harness):

| system | expected behavior | verified |
|---|---|---|
| `gold_oracle` | exact 100%, tap 0, wasted 0, phantom 0, cop-out 0, guessing 0 | ✓ |
| `always_noop` | 0% on cold orders; cop_out_rate exactly 0.4 (2/5, flag-tasks excluded by design); item_f1 n=3 — empty-vs-empty rows are null, never inflate | ✓ |
| `always_clarify_spam` | 0% on complete orders AND fails the single-slot clarify task (exact set equality — slot spam covers nothing) | ✓ |
| `blind_guesser` | guessing_rate > 0, fails off-menu + noop traps | ✓ |
| `thrashing_flasher` | exact pass (final state correct) while phantom=true AND wasted>0 — behavioral metrics fire independent of exactness | ✓ |
| `invalid_sku_only` | parse_error recorded, cart untouched, exact FAILS without the flag | ✓ |
| reproducibility | `regrade.py --json` twice → byte-identical stdout | ✓ |

## 4. Noise-bed provenance & SNR calibration proof

Beds are real slices of the v1 Ithaca tapes — zero synthetic static anywhere.
`cat dataset/noise_beds/manifest.json`:

| bed | source | slices | duration | sha256 (first 16) |
|---|---|---|---|---|
| `bed_cafe_r1` | rec25 full.mp3 (Qahwah, quiet-run ambient) | 6 | 13.95 s | `d9afb0869df59c81` |
| `bed_floor_r2` | rec24 full.m4a (SMPL grill/crowd floor) | 6 | 18.95 s | `3d6fc4f2dbf82f7d` |
| `bed_talker_r3` | rec25 sustained-speech runs | 3 | 12.6 s | `386b29089aa92154` |

Honest limitation, recorded in the manifest: segments are machine
energy-classified, not human-verified by ear. R1/R2 beds are the same
venue ambient at different loudness characters (Qahwah cafe vs SMPL
grill) — a venue-diversity fill should add more beds later.

Achieved-vs-target verification (anchored on the active speech window
`[0, speech_end_ms]`, from per-task recipes in `dataset/tasks/s*-r*/task.json`):

| regime | cells | target range | max error |
|---|---|---|---|
| r1 | 10 | 8.4–11.9 dB SNR | 0.00 dB |
| r2 | 10 | 0.0–4.5 dB SNR | 0.00 dB |
| r3 | 10 | 0.8–5.6 dB SIR | 0.00 dB |

(Error is structurally ~0 because the bed gain is solved analytically;
`tests/test_degrade.py` additionally proves byte-identical re-renders,
noise in the tail, and bandpass suppression on R4.)

## 5. 50-cell calibration sweep — inkling-batch (fixture spine)

90 calls, 0 errors: k=1 across all 50 cells + trials 1–2 on R0/R2.
Reproduce: `python3 regrade.py traces/ --dataset dataset --include-fixtures`
or `python3 scenarios/sweep_report.py`. **These are calibration numbers on
single-provider TTS fixture audio — not publishable benchmark results.**

| regime | n | exact | CI95 | itemF1 (n) | modF1 (n) | tap | p50 ms | p95 ms | wasted | phantom | copout | guess | McNemar vs r0 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| r0 | 10 | 90% | 60-98% | 86 (7) | 67 (3) | 0.10 | 2328 | 3308 | 0.00 | 0% | 10% | 0% | — |
| r1 | 10 | 70% | 40-89% | 100 (7) | 75 (4) | 0.20 | 2987 | 4318 | 0.00 | 0% | 0% | 0% | p=0.625 (3v1) |
| r2 | 10 | 50% | 24-76% | 71 (7) | 38 (4) | 0.40 | 2846 | 7946 | 0.00 | 0% | 30% | 0% | p=0.125 (4v0) |
| r3 | 10 | 40% | 17-69% | 62 (8) | 62 (4) | 0.40 | 2502 | 6462 | 0.00 | 0% | 20% | 0% | p=0.125 (6v1) |
| r4 | 10 | 90% | 60-98% | 93 (7) | 100 (3) | 0.10 | 2414 | 3207 | 0.00 | 0% | 0% | 0% | p=1.000 (0v0) |

pass^k:

| regime | tasks | pass^3 | per-task pattern |
|---|---|---|---|
| r0 | 10 | 90% | only s03 fails (000) |
| r2 | 10 | 50% | s01,s02,s06,s08,s10 consistent; s03,s04,s05,s07,s09 fail all three |

**Calibration assessment:**
- R0→R1→R2→R3 separates cleanly (90/70/50/50→40) — no floor, no ceiling
  except r0 at 90%, which is the spine being small, not the harness.
- McNemar is non-significant everywhere at n=10 — expected; the paired
  design means significance arrives with fill volume, no redesign needed.
- **R4 does not separate (90% = R0, McNemar 0v0).** Bandpass+codec+reverb
  alone doesn't stress Inkling — a drive-thru is noise AND channel.
  Recommendation: add `bed_floor` at 10–15 dB under the R4 chain, or
  accept R4 as a pure-channel control and say so in SCENARIOS.md.
  **Decision left to human (§8).**
- Consistency is noise-fragile: pass^3 holds 90% at R0 but halves at R2 —
  exactly the reliability signal the benchmark exists to expose.

## 6. Failure autopsy (all 28 failed rows, inspected individually)

Traces: `traces/inkling-batch/<task>-t<trial>.jsonl`. Two harness-side bugs
were found and fixed BEFORE this table (regression-locked): slot-values-are-mods
prompt ambiguity, and s09 gold omitting required `size` (now `item+size`,
validator-enforced). Everything below is genuine model behavior:

| task | regime/trials | what it did vs gold | root cause |
|---|---|---|---|
| s03 | r0 ×3 | asked "what size?" — customer SAID medium (clean audio!) | `over_refusal` — slot-binding failure on packed modifier phrase |
| s03 | r2 ×3 | asked which latte + light/extra ice | `over_refusal` under noise |
| s03 | r4 | correct mods but qty 3 | `acoustic_miss` — qty hallucination |
| s04 | r1 | rang double with phantom `everything+no_onions` | `acoustic_miss` |
| s04 | r2 ×3, r3 | total silence (empty_noop) | `acoustic_miss` — noise-induced shutdown |
| s05 | r2 ×3 | asked "which burger, double or triple?" — the cart already HAS the double on screen | `stateful_edit_fail` — clarification ignores initial_state, the core voice-to-UI failure |
| s05 | r3 | flagged phantom "bacon burger" unavailable | `bystander_bleed` |
| s07 | r2 ×3 | rang burger with phantom `just_cheese`, never flagged milkshake | `under_refusal` + acoustic mod phantom |
| s07 | r3 | flagged milkshake but never rang the valid burger, added needless clarification | `acoustic_miss` |
| s08 | r1, r3 | silence on a missing-slot task | `under_refusal` (noop where clarify required) |
| s09 | r1, r2 ×3 | guessed "matcha latte" and asked only size | `under_refusal` — resolves ambiguity by guessing instead of asking |
| s09 | r3 | asked item+other (close, wrong slots) | `acoustic_miss` |
| s10 | r3 | rang a double smash on a menu QUESTION | `bystander_bleed` — negative control catching phantom orders exactly as designed |

Distribution sanity: failures concentrate in r2/r3 (heavy noise/crosstalk)
and in the harder tags (mod-binding, stateful-edit, clarify-required) —
the trap families are trapping.

## 7. R5-wild candidate summary

`python3 scenarios/wild_scan.py` → `dataset/wild_candidates.json`:
19 v1 clips triaged, **5 plausible uninterrupted openers**:

| clip | est opener | est SNR | v1 family |
|---|---|---|---|
| rec24-02 | ~4.3 s | 8.3 dB | customizations_synonyms |
| rec24-05 | ~5.4 s | 12.5 dB | role_bystander |
| rec25-05 | ~5.0 s | 15.1 dB | customizations_synonyms |
| rec25-06 | ~5.7 s | 12.8 dB | customizations_synonyms |
| rec25-12 | ~6.8 s | 15.6 dB | customizations_synonyms |

Every entry: `expected_state: null`, `needs_human_label: true` — no gold
invented. Windows are transcript-structure estimates (~2.8 words/s), not
cuts. Real counter speech is turn-heavy, so honest expectation: several
more candidates exist but need by-ear extraction; 5 is the machine-visible
lower bound. SNR estimates are loudness-range proxies, not calibrated dB.

## 8. Human decision checklist

1. **R4 recipe**: add floor noise at 10–15 dB under the channel chain
   (recommended — pure channel does not separate), or keep as control?
2. **Spine masters**: current voices are macOS `say` single-provider —
   keep as permanent fixtures, or re-record as human/multi-provider TTS
   before the fill stage? (Either way they stay `fixture`-tagged and out
   of published boards; question is whether calibration itself should
   run on more realistic speech.)
3. **Wild labeling**: verify/trim the 5 `wild_candidates.json` openers
   by ear and write gold — nothing enters R5 without your labels.
4. **Model keys**: only Tinker/Inkling is wired locally. GPT-Realtime /
   Gemini / DeepSeek adapters need keys (OpenAI or OpenRouter + Google)
   before the multi-system sweep.
5. **Fill volume**: approve the n=40/bucket composition in SCENARIOS.md §3
   (≈200 clips) before recording effort starts.
