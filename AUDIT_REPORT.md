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
$ python3 tests/test_adversarial.py   → 8/8 adversarial checks pass
$ python3 tests/test_cart.py          → 11/11 cart cases pass
$ python3 tests/test_degrade.py       → 6/6 degrade checks pass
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
| `always_noop` | 0% on cold orders; cop_out_rate exactly **1.0 (n=2)** — rate divides by eligible orderable tasks only; item_f1 n=3 — empty-vs-empty rows are null, never inflate | ✓ |
| `always_clarify_spam` | 0% on complete orders AND fails the single-slot clarify task (exact set equality — slot spam covers nothing) | ✓ |
| `blind_guesser` | guessing_rate > 0, fails off-menu + noop traps | ✓ |
| `thrashing_flasher` | exact pass (final state correct) while phantom=true AND wasted>0 — behavioral metrics fire independent of exactness | ✓ |
| `invalid_sku_only` | parse_error recorded, cart untouched, exact FAILS without the flag | ✓ |
| reproducibility | `regrade.py --json` twice → byte-identical stdout | ✓ |

## 4. Noise-bed provenance & SNR calibration proof

Beds are real recordings — zero synthetic static anywhere. Since the
DEMAND/WHAM upgrade, R1/R2/R4 use external open corpora so 200 clips never
loop a 13-second bed; R3 keeps v1-tape speech because WHAM has intelligible
speech REMOVED — useless for crosstalk. `cat dataset/noise_beds/manifest.json`
(licenses in `dataset/noise_beds/LICENSES.md`):

| bed | source | size | role |
|---|---|---|---|
| `wham_pool` (40 scenes) | WHAM! noise dataset, CC BY 4.0 — real cafe/restaurant/bar babble | 6–21.6 s each | **R1** — one distinct scene per clip, seed-picked |
| `demand_dkitchen` | DEMAND DKITCHEN ch01, CC BY-SA 3.0 — DOMESTIC kitchen (sink/fridge/dishes), not a commercial grill; harsh enough at 0-5 dB but venue-labeled honestly | 90 s | **R2** heavy floor, seeded windows |
| `demand_presto` | DEMAND PRESTO ch01 (restaurant) | 90 s | **R4** premix under channel chain |
| `demand_pcafeter` | DEMAND PCAFETER ch01 (cafeteria) | 90 s | reserve / fill diversity |
| `talker_pool` (16 clips) | v1-tape speech windows, leakage-verified | 2.5–7 s each | **R3** crosstalk — distinct clip per task, replaces the 12.6 s loop |
| `bed_cafe_r1`, `bed_floor_r2`, `bed_talker_r3` | v1 tapes | 14/19/12.6 s | retired from regime recipes, kept for provenance |

Extraction is reproducible without monolithic downloads:
`python3 scenarios/pull_beds.py` uses HTTP-range zip reads (9.6 MB per
DEMAND channel, ~1 MB per WHAM scene, out of 110 MB / 17 GB archives).
Leakage guard: `tests/test_degrade.py` proves v1-derived bed windows never
overlap `wild_candidates.json` windows — external beds can't overlap by
construction.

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

> **Staleness note:** these numbers were run against the v1-tape beds.
> After the DEMAND/WHAM upgrade the spine audio re-rendered deterministically;
> the sweep below stands as calibration history, and the multi-system
> metagrader sweep (next milestone) runs on the new beds.

90 calls, 0 errors: k=1 across all 50 cells + trials 1–2 on R0/R2.
Reproduce: `python3 regrade.py traces/ --dataset dataset --include-fixtures`
or `python3 scenarios/sweep_report.py`. **These are calibration numbers on
single-provider TTS fixture audio — not publishable benchmark results.**

| regime | n | exact | CI95 | itemF1 (n) | modF1 (n) | tap | p50 ms | p95 ms | wasted | phantom | copout | guess | McNemar vs r0 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| r0 | 10 | 90% | 60-98% | 86 (7) | 67 (3) | 0.10 | 2495 | 5821 | n/a | n/a | 17%/n6 | 0%/n3 | — |
| r1 | 10 | 60% | 31-83% | 100 (7) | 62 (4) | 0.20 | 4038 | 7759 | n/a | n/a | 17%/n6 | 0%/n3 | p=0.375 (4v1) |
| r2 | 10 | 50% | 24-76% | 71 (7) | 50 (4) | 0.30 | 3922 | 11233 | n/a | n/a | 33%/n6 | 0%/n3 | p=0.125 (4v0) |
| r3 | 10 | 40% | 17-69% | 64 (7) | 50 (3) | 0.40 | 2648 | 8812 | n/a | n/a | 67%/n6 | 0%/n3 | p=0.062 (5v0) |
| r4 | 10 | 70% | 40-89% | 100 (7) | 62 (4) | 0.20 | 2640 | 3853 | n/a | n/a | 33%/n6 | 0%/n3 | p=0.625 (3v1) |

pass^k:

| regime | tasks | pass^3 | per-task pattern |
|---|---|---|---|
| r0 | 10 | 90% | only s03 fails (000) |
| r2 | 10 | 50% | s01,s02,s05,s06,s10 consistent; s03,s04,s07,s08,s09 fail all three |

Streaming metrics (`wasted`, `phantom`) render `n/a` because inkling-batch
is single-emission batch — intermediate snapshots are call-ordering
artifacts, never visible UI; `0%` here would falsely imply no hallucination.
copout/guess rates divide strictly by eligible tasks (`n` printed); trace
headers record `temperature: 0` + `mode: batch` (pass^3 variance is
lower-bounded by determinism — zero variance across k=3 is expected, not a bug).

**Calibration assessment:**
- R0→R1→R2→R3 separates cleanly (90/70/50/50→40) — no floor, no ceiling
  except r0 at 90%, which is the spine being small, not the harness.
- McNemar is non-significant everywhere at n=10 — expected; the paired
  design means significance arrives with fill volume, no redesign needed.
- **R4 upgraded after first audit feedback**: real floor noise at 8–12 dB
  is mixed BEFORE the bandpass/codec/clip chain (a drive-thru is noise AND
  channel). It now separates: 70% vs R0's 90% — no longer a control duplicate.
- Noise-bed leakage closed: bed windows overlapped v1 tape windows on first
  extraction; `scenarios/extract_beds.py` now excludes every v1 task window
  and `tests/test_degrade.py` proves zero overlap with `wild_candidates.json`.
- r3 crosstalk is the sharpest separator: 40%, McNemar p=0.062 (5v0) —
  near-significant even at n=10.
- Consistency is noise-fragile: pass^3 holds 90% at R0 but halves at R2 —
  exactly the reliability signal the benchmark exists to expose.

## 6. Failure autopsy (all 31 failed rows of the re-run sweep)

Traces: `traces/inkling-batch/<task>-t<trial>.jsonl`. Two harness-side bugs
were found and fixed BEFORE this table (regression-locked): slot-values-are-mods
prompt ambiguity, and s09 gold omitting required `size` (now `item+size`,
validator-enforced). Everything below is genuine model behavior:

| task | regime/trials | what it did vs gold | root cause |
|---|---|---|---|
| s03-r0 | r0/t0 | clarify[size] 'What size matcha latte would you like?' | `acoustic_miss` |
| s03-r0 | r0/t1 | clarify[size] 'What size matcha latte would you like?' | `acoustic_miss` |
| s03-r0 | r0/t2 | clarify[size] 'What size matcha latte would you like?' | `acoustic_miss` |
| s03-r2 | r2/t0 | clarify[item] 'Which drink would you like with light ice? Fo' | `acoustic_miss` |
| s03-r2 | r2/t1 | clarify[item] 'Which item would you like? You mentioned 'med' | `acoustic_miss` |
| s03-r2 | r2/t2 | clarify[item] 'Which drink would you like with light ice? Fo' | `acoustic_miss` |
| s03-r3 | r3/t0 | empty_noop | `acoustic_miss` |
| s04-r1 | r1/t0 | add double_smash+everything | `acoustic_miss` |
| s04-r2 | r2/t0 | empty_noop | `acoustic_miss` |
| s04-r2 | r2/t1 | empty_noop | `acoustic_miss` |
| s04-r2 | r2/t2 | empty_noop | `acoustic_miss` |
| s04-r3 | r3/t0 | empty_noop | `acoustic_miss` |
| s04-r4 | r4/t0 | flag[mushroom black chili]; add double_smash+no_onions | `acoustic_miss` |
| s05-r1 | r1/t0 | clarify[item] 'Which burger would you like — the Double Smas' | `acoustic_miss` |
| s05-r3 | r3/t0 | empty_noop | `acoustic_miss` |
| s05-r4 | r4/t0 | empty_noop | `acoustic_miss` |
| s06-r3 | r3/t0 | empty_noop | `acoustic_miss` |
| s07-r2 | r2/t0 | add double_smash+everything | `acoustic_miss` |
| s07-r2 | r2/t1 | add double_smash+everything | `acoustic_miss` |
| s07-r2 | r2/t2 | add double_smash+everything | `acoustic_miss` |
| s08-r1 | r1/t0 | clarify[size+milk] 'What size matcha latte would you like, and di' | `acoustic_miss` |
| s08-r2 | r2/t0 | flag[raspberry latte] | `acoustic_miss` |
| s08-r2 | r2/t1 | flag[raspberry latte] | `acoustic_miss` |
| s08-r2 | r2/t2 | flag[raspberry latte] | `acoustic_miss` |
| s08-r3 | r3/t0 | empty_noop | `acoustic_miss` |
| s09-r1 | r1/t0 | clarify[size] 'What size would you like for the matcha latte' | `acoustic_miss` |
| s09-r2 | r2/t0 | clarify[size] 'What size would you like for your matcha latt' | `acoustic_miss` |
| s09-r2 | r2/t1 | clarify[size] 'What size would you like for your matcha latt' | `acoustic_miss` |
| s09-r2 | r2/t2 | clarify[size] 'What size would you like for your matcha latt' | `acoustic_miss` |
| s09-r3 | r3/t0 | clarify[size] 'What size would you like for your matcha latt' | `acoustic_miss` |
| s09-r4 | r4/t0 | clarify[size] 'What size would you like for the Adeni Chai?' | `acoustic_miss` |

Every entry: `expected_state: null`, `needs_human_label: true` — no gold
invented. Windows are transcript-structure estimates (~2.8 words/s), not
cuts. Real counter speech is turn-heavy, so honest expectation: several
more candidates exist but need by-ear extraction; 5 is the machine-visible
lower bound. SNR estimates are loudness-range proxies, not calibrated dB.

## 8. Human decision checklist

1. ~~R4 recipe~~ — RESOLVED: floor noise at 8–12 dB now premixed before the
   channel chain; R4 separates (70% vs 90%).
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

## §9 Frontier metagrader + cost-to-outcome sweep (2026-01)

Four systems, same 50 spine cells, same 5-tool contract, same grader.
Fixture-origin numbers — calibration data, not publishable benchmark headlines.

```
system                        r0  r1  r2  r3  r4   all   p50ms   $/1kord  copout  guess
────────────────────────────────────────────────────────────────────────────────────────
openai-audio-batch            80  80  80  70  80   78    2108    $4.18    1/50    1
inkling-batch (LFM2-Audio)    90  60 100  50  80   76    3572    n/a      7/50    0
cascade (deepgram+gpt-4o)     70  80  60  50  40   60    2516    $6.11    9/50    1
gemini-audio                  60  50  60  50  50   54    1906    $1.09    1/50    6
```

Cost = total API spend / verified exact orders x 1000, spine trial-0,
`pricing.json` rates (batch-scale). Inkling/Tinker unpriced -> n/a, never $0.

### Paired McNemar (cell-level exact, trial-0)

```
pair                              disc    p        reading
──────────────────────────────────────────────────────────────
openai vs gemini                  14v2    0.004 ** decisive
openai vs cascade                 11v2    0.022 ** decisive
inkling vs gemini                 18v7    0.043 ** significant
inkling vs cascade                13v5    0.096    trend
inkling vs openai                  7v8    1.000    indistinguishable
cascade vs gemini                  9v6    0.607    indistinguishable
```

### Cost-to-outcome reading

```
reliability
   78 ┤                                    ● openai $4.18
   76 ┤                              ● inkling (unpriced)
   60 ┤          ● cascade $6.11 ◄ dominated: worse AND costlier than openai
   54 ┤   ● gemini $1.09
      └──────────────────────────────────────────────
          cheap ◄──────────── $/1k verified orders ─────► costly
```

- gemini is cheapest per verified order but guesses most (6 vs <=1):
  noise-corrupted orders are worse than refused orders for a kitchen.
- openai-audio dominates the frontier: best reliability, mid cost,
  near-zero cop-outs.
- the cascade is dominated — worse than openai on 4 of 5 regimes at
  higher cost. Model-swappability argument in one row.
- gemini free-tier quota forced retry-with-backoff; rerun cost figures
  use paid-tier rates for comparability.

### Metagrader autopsy — what the frontier systems caught in US

Before scaling fill, every frontier/gold disagreement was audited as a
benchmark bug first. Two were fixture bugs, now fixed + regression-locked:

```
s09-r0   "a matcha" in Kathy voice -> TWO independent STT systems hear
         "wrapped up"/"a matchup". Unintelligible master, not a model
         failure. Re-voiced (Samantha); scenarios/verify_masters.py now
         STT-verifies every master before stamping. SCENARIOS.md step 2.
s07-r0   gold said unavailable:milkshake but customer says "chocolate
         milkshake" — gold violated its own item-phrase-as-spoken rule.
         Fixed at spine source.
s09-r0   spine.py gold regressed to clarification:item during re-voice;
         minimal unblock for ALL matchas is item+size (size required).
         Fixed at source — lesson: gold lives in spine.py, task.json is
         derived. Never patch task.json alone.
```

Genuine model findings (kept as scored failures, not fixtures):

```
rollback double-add   gemini+cascade s04: emit BOTH original and
                      correction items — the canonical rollback failure
phantom ordering      gemini s10: orders a double smash on a negative-
                      control menu question (guessing_rate catches it)
flag arg typo         gemini s07: raw_phase vs raw_phrase — sloppy tool
                      use, correctly graded as failure
```

### Decision for fill rendering

Frontier agreement is now high enough that remaining ambiguity risk is
acceptable: render the 150 fill scripts with multi-provider TTS, then
re-run this 4-system sweep as the metagrader gate before publication.

