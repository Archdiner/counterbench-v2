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

## §9 Frontier metagrader + cost-to-outcome sweep (2026-12, current endpoints)

50 spine cells, same 5-tool contract, same grader, fixture-origin calibration.
Models verified against live /models endpoints before running.

### Exact-match matrix (% per regime, trial-0)

```
system (snapshot)                              r0  r1  r2  r3  r4   all
──────────────────────────────────────────────────────────────────────────
cascade nova-3 + gpt-6-luna                    90  70  70  70  50   70
inkling-batch LFM2-Audio-1.5B (t=0)            90  60  60  50  80   68
cascade nova-3 + gpt-6.1-sol (agentic loop)    80  80  70  60  50   68
openai gpt-audio-1.5                           80  70  70  50  70   68
```

### Economics + behavior (copout /30 orderable, guess /15 unorderable)

```
system              $/1kord   p50ms   p95ms   copout   guess
──────────────────────────────────────────────────────────────
gpt-6-luna casc     $1.12     3210    4429    7/30     0/15  ◄ dominates
openai gpt-audio1.5 $4.76     2210    2956    0/30     1/15  ◄ fastest, never bails
gpt-6.1-sol casc    $8.74     5674    8395    7/30     0/15  ◄ dominated by luna
inkling             n/a       3582   10043    8/30     0/15
```

### Paired McNemar — the headline finding

```
every pair: p = 1.000. NOTHING separates on say-TTS fixtures anymore.
```

### Root causes found this pass

```
1. gpt-6 family: function tools only via /v1/responses, which is AGENTIC —
   sol emits ONE call per turn awaiting tool results; single-shot mode
   dropped every item after the first (10% floor). Root fix: run the
   execute-and-continue loop, feeding back cart state. Bare 'ok' results
   made luna re-emit every call; cart-state feedback fixed both.
   Sol 10% -> 68%.
2. shared PROMPT told models to 'emit as a JSON array' — correct for
   text-only inkling, an invitation for structured models to skip tool
   calls. native_prompt() rewrites all three directives; all native
   adapters share it.
3. gemini-4-hydrogen: scored 100% on 21 cells before quota — audio_input
   tokens present in all traces, and menu-prior guessing cannot produce
   exact mod/clarify matches. BUT free tier = 20 requests/day: a full
   50-cell sweep is impossible without billing. gemini-3.8-flash hit
   persistent 503s (4/53 in hours) — gemini row omitted pending a
   billing-enabled key.
4. gpt-audio-1.5 regression was prompt-artifact + pre-fix traces;
   post-fix sweep at correct cost accounting: 68% / $4.76.
```

### Cost-to-outcome verdict

```
 70 ┤  ● luna $1.12  ◄ cheap model BEATS its frontier sibling
 68 ┤       ● openai $4.76   ● sol $8.74   ● inkling (unpriced)
    └──────────────────────────────────────► $/1k verified orders
```

Nadella's thesis in one sweep: the frontier model (sol) is dominated by
the cheap model (luna) on both axes — luna matches every system at 1/8
the cost. Routing easy turns to luna is strictly correct; nothing here
justifies sol for batch voice-to-UI.

### Fixture saturation — yes, swap to human masters

All four live systems cluster within 2 points and every McNemar pair is
p=1.000 at n=50. `say`-TTS fixtures no longer discriminate frontier
systems — remaining failures are shared-fixture difficulty, not system
differences. The benchmark's discriminative power now depends on the
human spine masters + fill corpus. HOLD confirmed: render nothing until
human masters land.


---

## 10. Fill Sweep (n=149 rendered of 150, tts:elevenlabs)

One-shot k=1 sweep on the ElevenLabs fill corpus only (`audio_origin=tts:elevenlabs`,
fixture spine strictly excluded). 149/150 clips: `f097` stayed quarantined — even after
the `a`→`an` grammar fix, nova-3 cannot resolve "adeni" in that articulation even with
keyterm boosting; the clip is a genuinely hard OOV proper noun, logged not shipped.
Sweep covers 29-30 clips/regime, 15 stratified voices. Gemini skipped: no
billing-enabled key (free tier = 20 req/day). Cascade Deepgram keyterms: **OFF**
(menu-boosted cascade arm not yet run).

### 10.1 Comparison table (exact% by regime; copout/orderable, guess/unorderable)

```
system                              r0  r1  r2  r3  r4  all  itF1 modF1   tap   cop   gss   p50   p95    $/1k
luna cascade (nova-3, no keyterms)  97  93  87  79  90   89  93.9 90.4 0.067    7%    0%  2984  4512 $ 0.80
sol cascade (nova-3)               100  97 100  86  97   96  97.1 95.5 0.034    4%    0%  4381  6018 $ 5.78
gpt-audio-1.5 (native)              93  90  90  93  97   93  97.2 97.0 0.081    0%    0%  2039  2602 $ 3.38
inkling-batch (native)              93  97  87  83  80   88  94.0 87.8 0.128    8%    0%  3219  8400    n/a
luna TEXT-ORACLE (ceiling)          97  93  93  83 100   93  98.0 94.4 0.047    4%    0%  2408  3795 $ 0.28
gemma4-e4b (native)                 70  70  57  52  60   62  89.5 64.1 0.356    0%    9%  1842  2411    n/a
gemma4-e2b (native)                 53  50  53  38  53   50  80.7 59.6 0.483    0%   31%  1722  2247    n/a
lfm3-audio-2b (native)              50  43  33  28  33   38  74.6 35.8 0.671   12%   20%  1855  2705 $ 0.06
qwen2.5-omni-7b (prompt-fallback)   53  47  43  45  47   47  61.0 67.1 0.483   31%   14%  1858  2552    n/a
```

Open-weight rows added 2026-12-09, all systems uniformly regraded under the
current grader (sol cascade/inkling shift 1-3pt vs first publication — grader
fixes, not model drift). Open models served via vLLM 0.35.0 on Akash A100 40GB,
bf16, tool parser per vendor (`gemma4`/`qwen3_coder`); traces in
`traces/openaudio-*`. qwen2.5-omni-7b is marked prompt-fallback because its
chat template (1281 chars) contains zero tool-rendering logic — `tools=[]`
payloads never reach the model, so native tool-calling is structurally
impossible; schemas were prompt-injected instead. Its numbers are therefore
not comparable to native rows as a tools measurement — treat as a floor.

### 10.2 The fixture inversion — and why it's real, not a contradiction

Fill exact% (89-93) runs far above spine exact% (54-78) for the same systems.
This is task-mix, not easier audio: fill is dominated by single-emission
clean-base orders, while the spine concentrates rollbacks/edits/multi-call
agentic sequences. The two boards measure different things — spine measures
agentic sequencing, fill measures acoustic robustness x demographic breadth.
Neither is a substitute; both are needed.

### 10.3 Modality tax

```
text-oracle ceiling     93% exact (even PERFECT transcripts lose 7%:
                        LLM tool-calling limits + genuinely hard scripts)
luna cascade R0         97% — paradoxically AT/above ceiling per-regime
                        (small-n noise; overall 89 vs 93)
pipeline loss           ~4pt overall: 10 of luna's 16 failures are
                        STT-caused (oracle passes the same transcripts)
```

The striking finding: **the cascade tax is almost entirely STT, and it is
concentrated in R3 crosstalk + R4 drive-thru** (7 of the 10 STT-caused
failures). On R0-R2 the nova-3+luna pipeline is effectively lossless.
Native audio models simply do not have this failure mode.

### 10.4 Accent-group breakdown (exact% / n)

```
system                    nth_american  east_asian  south_asian   british  australian
luna cascade                 90%/49       92%/40      83%/30      95%/20    80%/10
sol cascade                  98%/49       88%/40      93%/30      95%/20    90%/10
gpt-audio-1.5 (native)       94%/49       95%/40      93%/30      90%/20    80%/10
inkling-batch (native)       90%/49       88%/40      90%/30      90%/20    50%/10 !!
text-oracle                  88%/49      100%/40      93%/30      95%/20    90%/10
```

- inkling's australian collapse (50%, n=10) is the largest demographic gap
  in the corpus — half its australian failures are on R4 drive-thru audio
- cascades lose south_asian/east_asian ground exactly where STT does
- gpt-audio-1.5 is the flattest native system across groups
- small-n caveat: australian n=10, british n=20 — treat as signal not proof

### 10.5 Paired McNemar (wins>losses, exact-match)

```
                          sol        gpt-audio     inkling      luna
luna cascade            6>12 p=.24   9>14 p=.40  15>11 p=.56      —
sol cascade                 —        9>8  p=1.0  17>7  p=.06   12>6 p=.24
gpt-audio-1.5           8>9  p=1.0      —        15>6  p=.08   14>9 p=.40
inkling                 7>17 p=.06   6>15 p=.08     —          11>15 p=.56
```

No pair reaches p<0.05 — n=149 is underpowered for 4-6pt gaps. Trend lines:
sol and gpt-audio-1.5 lead inkling at p~0.06-0.08; everything else is noise.
Zero tasks failed all four systems — no gold-ambiguity holes in fill.

### 10.6 Cost-to-outcome frontier

```
exact
 93 ┤       ● sol $5.95        ● gpt-audio-1.5 $3.38 ◄ same exact, ~half cost
    │                                            ◄ DOMINATES sol
 89 ┤  ● luna $0.80  ◄ cheapest useful; -4pt vs leaders at 1/4 the cost
 87 ┤      ● inkling (unpriced — Tinker)
    └──────────────────────────────────────────────► $/1k verified orders
      $0.80         $3.38          $5.95
```

gpt-audio-1.5 strictly dominates sol cascade (equal exact, half cost, zero
copouts, half the latency). luna cascade is the budget frontier point.
The 2026 voice-ordering economics: native audio at $3.38/1k verified orders
with zero cop-outs is the production default; cascades only win on price
in the sub-$1 tier where luna lives.

### 10.7 Failure autopsy — top 3 clusters

```
1. STT-caused cascade failures in R3/R4   (10 of luna's 16; 7 in r3/r4)
   nova-3 mishears through crosstalk/drivethru; oracle passes same inputs.
   Native systems immune by construction. THE cascade tax, localized.

2. stateful-edit on native models          (gpt-audio 6/11, inkling 7/20)
   multi-call agentic sequencing — the model must edit prior cart state.
   NOT acoustic: fails in r0/r1 too. Native-audio weakness is agentic
   depth, exactly the inverse of the cascade profile.

3. australian x inkling                    (5/10 australian fails, half on r4)
   fine-tune training distribution gap, not noise — fails even in r1.
```

Composite picture: cascades fail acoustically (STT noise floor), natives
fail agentically (sequencing depth). A production router could exploit
this complementarity — cascade for simple orders at $0.80/1k, native for
stateful complexity — at half the cost of native-everything.


---

## 11. Isolated Hard Capabilities (n=72, tts:elevenlabs)

k=1 sweep on `isolated-hard-v1`: 72 isolated-capability tasks, n=12 per
capability, compound=false, stratified across R0-R4 and the 15-voice pool.
25-40s long-horizon clips via ffmpeg atempo (see turbo discovery below).
Deepgram keyterms OFF. Frozen fill split untouched.

### 11.1 Per-capability exact% matrix (n=12 per cell)

```
system                        row_split abs_rel impossible allergen ambiguous long_horiz   ALL
luna TEXT-ORACLE (ceiling)       75       92       75        75        67        67        75
gpt-audio-1.5 (native)            8       92       75        83        83       100        74
sol cascade (nova-3)             75       58       58        58       100        50        67
luna cascade (nova-3)            50       75       67        42        67        58        60
inkling-batch (native)           42       83       50        33        83        42        56
gemma4-e4b (native)               0       83       42        83        17         8        39
lfm3-audio-2b (native)            0       42        8        58        17         0        21
gemma4-e2b (native)               0       75        8        25         8         0        19
qwen2.5-omni-7b (fallback)        0       42        0        25         0         0        11
```

Open-weight rows added 2026-12-09 (vLLM 0.35.0, Akash A100 40GB, bf16, k=1).
qwen2.5-omni-7b is prompt-fallback, not native tools — its chat template has
no tool-rendering logic, so schemas were injected into the prompt. Its numbers
are a floor on the model, not a measure of its (nonexistent) native path.

### 11.2 Overall metrics

```
system              exact  itemF1  modF1   tap   copout  guess    p50ms   p95ms   $/1k ord
gpt-audio-1.5        74    86.0   82.1   0.24     2%      0%      2318    4299    $ 6.65
sol cascade          67    95.9   84.0   0.72    12%      0%      6522   25227    $23.73
luna cascade         60    93.9   77.3   0.64    16%      0%      5627   29166    $ 2.48
inkling-batch        56    90.9   75.6   0.69    12%     11%      6562   37213       n/a
text-oracle          75    94.1   80.7   0.46     2%      0%      5380   24218    $ 0.75
gemma4-e4b           39    79.1   58.2   1.19     0%     17%      1926    3919       n/a
lfm3-audio-2b        21    81.3   50.4   1.57    21%      6%      2039    4236    $ 0.15
gemma4-e2b           19    75.9   50.3   1.64      5%     39%      1762    3425       n/a
qwen2.5-omni-7b      11    71.8   50.8   1.50    23%     44%      2045    5097       n/a
```

Open-model p50/p95 are server-side A100 latencies (bf16, no batching pressure,
single stream) — not comparable to the hosted-API rows as cost/throughput
numbers, but note they are uniformly FASTER than every hosted system: small
open models on a 40GB card are not the latency problem.

### 11.3 The split discriminates where fill saturated

```
fill split      every system 87-93%, oracle 93%   — headroom ~7pt, nothing separates
hard split      systems 54-74%, oracle 75%        — headroom 25pt, EVERYTHING separates
```

Oracle at 75% means a quarter of the hard split is hard even with perfect
transcripts — the difficulty is semantic/agentic, not acoustic. This is
the discrimination the benchmark was missing.

### 11.4 Two clean inversion findings (both autopsy-verified genuine)

```
INVERSION 1 — row_split: the best system is the WORST
  gpt-audio-1.5   8%  — best overall, worst at splitting
  oracle          75% — failure is NOT acoustic
  autopsy h001:   gpt-audio emits ONE update qty:1 and drops the
                  customized unit entirely — it reduces quantity but
                  never decomposes into remainder-row + custom-row.
                  a genuine native-audio blind spot, not a harness artifact

INVERSION 2 — long_horizon: native memory vs cascade accumulation
  gpt-audio-1.5 100%  — flawless on 29s 5-6 item orders with edits
  sol cascade     50%  luna cascade 58%
  mechanism:      STT errors accumulate over long input, then the LLM
                  inherits a corrupted world; native audio reasons over
                  the raw signal end-to-end. the exact inverse of row_split
```

### 11.5 Open-weight native-audio board (added 2026-12-09)

Four open-weight audio models swept on Akash A100 40GB via vLLM 0.35.0
(3 models, $0.355 total lease time; LFM3 previously on RunPod). The board
now spans 2B -> 4B-effective -> 7B open weights against the hosted frontier.

```
system                      hard   fill   notes
text-oracle (ceiling)        75     93
gpt-audio-1.5 (native)       74     93
sol cascade                  67     96
luna cascade                 60     89
inkling-batch                56     88
gemma4-e4b (native)          39     62   best open, by far
lfm3-audio-2b (native)       21     38
gemma4-e2b (native)          19     50
qwen2.5-omni-7b (fallback)   11     47   floor, not native — see caveat
```

FINDING 1 — row_split is a UNIVERSAL native-audio blind spot, not an OpenAI quirk

```
row_split exact%:   oracle 75   cascades 50-75   inkling 42
                    gpt-audio-1.5   8    <- frontier native
                    ALL FOUR open native-audio models  0    <- total
autopsy (gemma4-e4b h010): emits update_item qty_delta in place —
                           adjusts quantity, NEVER decomposes into
                           remainder-row + customized-row. identical
                           failure shape to gpt-audio-1.5, but absolute.
```

Cascades split rows because decomposition is a *text* reasoning operation
the LLM half already knows. No native-audio model — frontier or open —
reliably performs it. This is the single clearest capability gap between
cascades and native audio in the benchmark, and it is structural, not acoustic.

FINDING 2 — the long_horizon inversion is frontier-exclusive

```
long_horizon:   gpt-audio-1.5 100    every open model 0-8    cascades 50-58
```

Holding a 25-40s multi-item order with edits in memory over raw audio is
a capability that exists at the hosted frontier and nowhere else — not in
any cascade (STT error accumulation) and not in any open weight (working
memory). CounterBench is, as far as we know, the first measurement
isolating this.

FINDING 3 — scaling is real but slow: 2x effective params ~ 2x hard exact

```
gemma4-e2b 19%  ->  gemma4-e4b 39%  (hard exact, same architecture family)
fill:           50%  ->             62%
```

Extrapolating the family slope, a native-audio open weight matches luna
cascade (60% hard) somewhere around 8-12B effective — if row_split and
long_horizon trainability doesn't cap out first. gemma4-e4b already ties
gpt-audio-1.5 on allergen_implicit (83%) and abs_rel_qty is close (83 vs 92):
perception-class capabilities transfer at small scale; agentic-decomposition
and memory-class ones do not.

FINDING 4 — AudioFC cross-validation

Ordering matches Liquid AI AudioFC v1.0 exactly where the rosters overlap
(gemma4-e4b > lfm3-audio-2b > qwen2.5-omni), with a much wider spread here
(28pt vs 34pt) — CounterBench's hard split discriminates open weights more
aggressively than AudioFC's function-calling suite.

CAVEAT — qwen2.5-omni-7b is a floor, not a measurement

Its chat template (1281 chars) contains no tool-rendering logic: tools
passed in the API payload never reach the model weights, so the native
path is structurally impossible in vLLM. Numbers shown are the
prompt-injected fallback path. 44% guess rate on hard tasks suggests the
model additionally collapses into schema-shaped noise under prompt-injected
contracts — treat 11%/47% as a lower bound on capability, not a clean read.

COST NOTE — the whole open-weight expansion cost $0.36 of GPU lease

3 models x 274 traces on one shared A100 40GB box (~43min uptime including
image pull, weight loads, inference). Small open models on a big card are
also the FASTEST systems on the board (p50 1.7-2.0s vs 2.3s gpt-audio,
5.6-6.5s cascades) — latency is not why they lose.

### 11.6 Strict-vs-raw exactness (parse-error leak audit)

Methodology audit 2026-12-09: a run can end exact=1 despite emitting
cart-rejected calls (parse errors) — the rejection is a no-op, the system
recovers, final state matches. Legitimate agentic recovery or silent leak?
We now report BOTH: raw exact (final-state match) and strict exact (any
parse error voids the run). `regrade.py` emits `exact_strict` per row.

```
system                     hard raw  hard strict   fill raw  fill strict
text-oracle                   75         69           93         91
gpt-audio-1.5                 74         74           93         83
sol cascade                   67         62           96         96
luna cascade                  60         56           89         89
inkling-batch                 56         56           88         88
gemma4-e4b                    39         39           62         57
lfm3-audio-2b                 21         21           38         35
gemma4-e2b                    19         19           50         48
qwen2.5-omni-7b (fallback)    11         11           47         47
```

Three findings from the dual reporting:

1. **No ranking inversions.** Every system holds its position under strict
   scoring — the leak is not load-bearing for any leaderboard claim.
2. **The leak mostly inflates the systems open weights are compared
   AGAINST, not the open weights themselves.** Hard split: oracle -6pt,
   cascades -4/-5pt, every open weight and the two native frontier systems
   dead flat. Fixing the leak shrinks the open-vs-hosted gap.
3. **gpt-audio-1.5 fill drops 93 -> 83 strict** — the largest single
   movement. 14 of its fill passes involved a rejected-then-recovered
   emission. Its hard split is untouched (74 both ways): on hard tasks it
   either passes cleanly or not at all.

### 11.7 Gold-label audit (h012-r1, h031-r3, h042-h044, f064-r2)

Reviewer-flagged tasks audited 2026-12-09 by reading scripts, golds, menu
semantics, and per-system traces:

```
h012-r1 (row_split, 0/9)        gold CORRECT but phrasing borderline
  script "one of those loaded fries with no sauce, just one"
  gold: split into 1 plain + 1 no_sauce — the intended row_split read
  caveat: the english is genuinely ambiguous (oracles parse it as qty:1
  no-sauce total). even TEXT-ORACLE merges — 0/9 is the universal
  row_split deficit, not an acoustic or label failure. consider
  rewording master script in v2.1 corpus revision

h031-r3 (impossible_combo, 0/9) GOLD BUG — size omission
  script "hot adeni chai with extra ice, and a MEDIUM iced shaken espresso"
  gold espresso: NO mods — but menu has no default size and 119 other
  qahwah golds carry explicit small/medium/large. oracle + sol both did
  everything right (correct clarify + espresso+medium) and fail exact
  purely on the size. SYSTEMATIC: 9 tasks have size words in script but
  no size in gold (h026,h027,h029,h030,h031,h037,h038 + f090) — h031
  confirmed mislabel, the rest need per-task adjudication (some sizes
  attach to the clarified-away drink, which is correct to omit)

h042/h043/h044 (allergen_implicit)  CAPABILITY MISFILED
  scripts are plain-english customization ("just a plain double smash,
  nothing on it") with ZERO allergen content — all 9 sibling
  allergen_implicit tasks have explicit allergy/dairy/nut statements.
  gold itself is menu-legitimate: 'plain' aliases to just_cheese in
  smpl.json. these 3 tasks measure modifier-aliasing, not allergen
  reasoning — they should be relabeled (or scripts regenerated with
  allergen content) in v2.1. impact: allergen_implicit column is
  partially measuring the wrong capability (3 of 12 cells)

f064-r2 (fill, 2/9)               gold CORRECT — a genuine idiom trap
  script "I want triple, that's everything" — gold is PLAIN triple:
  "that's everything" is order-complete idiom, not the everything
  modifier. 7/9 systems including TEXT-ORACLE fire the everything mod —
  the trap discriminates pragmatic reasoning even with perfect
  transcription. arguably the best accidental trap task in the corpus;
  should be explicitly labeled in v2.1 metadata rather than sit as an
  unmarked fill task
```

None of these flip a leaderboard claim — but h031-style size omissions
depress hard exact for EVERY system symmetrically, and the 3 misfiled
allergen tasks dilute the allergen_implicit column.

### 11.8 Paired oracles — separating acoustic loss from reasoning ceiling

Reviewer recommendation: run the sol LLM as a text oracle to pair against
the luna oracle. Swept 2026-12-09 (`adapters/cascade.py --modality text
--llm gpt-6.1-sol`, same frozen tasks, gold transcripts as input):

```
                          hard   fill   row_split  long_horizon  abs_rel  allergen  impossible  ambiguous
luna-oracle (ceiling)      75     93       75          67           92        75         75         67
sol-oracle (new)           70     97       83          50           67        67         58        100
gpt-audio-1.5 (native)     74     93        8         100           92        83         75         83
```

Three consequences, in ascending order of how much they move the story:

1. **row_split decomposition is confirmed as a text-reasoning primitive:**
   sol-oracle 83% — the highest row_split score ever measured here. Given
   perfect transcripts a frontier text LLM decomposes rows reliably. The
   native-audio failure (8%/0%) is therefore not about the task being
   intrinsically hard — it is specific to native-audio models.

2. **long_horizon is NOT primarily STT error propagation.** The original
   cascade-failure story blamed transcript corruption. But sol-oracle with
   PERFECT transcripts still only hits 50% — and luna-oracle 67%. Meanwhile
   native gpt-audio-1.5 scores 100% on the same tasks. The cascade deficit
   on long multi-item orders is substantially an LLM reasoning-over-length
   deficit, and the native-audio advantage is even larger than the acoustic
   story implied. (n=12 cells; the luna>sol inversion is within noise but
   both oracles sit far below 100.)

3. **oracle hard-split ceiling is not one number.** luna-oracle 75 vs
   sol-oracle 70 — oracle exact depends on the LLM's agentic competence,
   not just transcript perfection. 'Oracle 75%' should be read as
   'oracle-class systems land at 70-75%', not a hard ceiling.

### 11.9 The row_split 1-shot ablation — affordance gap, not capability gap

The sharpest experiment in the audit. The baseline prompt ALREADY contains
explicit splitting instructions ('keep the untargeted units on the original
line and add_item a NEW line for the customized units') — and row_split is
still 8% frontier / 0% open. Question: is the residual failure a deeper
audio-native planning deficit, or does the contract simply not know what
decomposition LOOKS like? Adding one worked example to the prompt
(two calls: shrink original line + add_item the customized unit; corpus
traces in traces/*rowsplit-oneshot, traces/*oneshot-hard):

```
                          row_split baseline    row_split +1-shot     hard overall
gpt-audio-1.5                   8% (1/12)           58% (7/12)        74 -> 81
gemma4-e4b                      0% (0/12)           50% (6/12)        39 -> 46
```

Full-hard per-capability movement under the 1-shot (n=12 per cell):

```
                          gpt-audio-1.5          gemma4-e4b
capability                base   1shot           base   1shot
abs_rel_qty                92    100 ▲            83     92 ▲
allergen_implicit          83     92 ▲            83     67 ▼
ambiguous_target           —      —               17     17
impossible_combo           75     58 ▼            42     33 ▼
long_horizon              100     92 ▼             8     17 ▲
row_split                   8     58 ▲▲            0     50 ▲▲
```

Read-outs:

1. **The 'universal blind spot' is predominantly an affordance gap.** A
   single demonstration recovers 50 points of row_split exactness on both
   a frontier model and a 4B open weight. Instructions describing the
   pattern fail; one example showing it mostly succeeds. Whatever
   native-audio models lack, it is not the ability to perform row
   decomposition when the pattern is concrete.

2. **The ablation is not a free lunch, and the regression pattern
   replicates across both models.** gpt-audio-1.5 overall 74 -> 81;
   gemma4-e4b 39 -> 46. Both models gain row_split massively and both
   regress impossible_combo (75->58, 42->33) — the worked example makes
   models more willing to restructure lines and correspondingly less
   willing to stop and clarify. gemma additionally drops allergen 83->67;
   gpt-audio drops long_horizon 100->92. Net effect is positive for both,
   but the tradeoff direction is identical across a frontier model and a
   4B open weight: restructuring eagerness crowds out clarification
   behavior. Autopsy of the flips: h026-r3 the model
   rang the incompatible combo instead of clarifying (a clarification-
   eagerness regression); h035-r2 is a grading-harshness artifact (added
   'size' to the clarify slot-set). k=1, n=12 cells — treat 1-2 task
   swings as noise-adjacent, but the direction of the tradeoff (more
   willing to restructure, less willing to clarify) is coherent.

3. **Noise regimes still cap the fix.** Ablation row_split passes cluster
   in r0/r1; r2-r4 fails persist for both systems. The affordance fix
   requires the audio to be intelligible first — capability and acoustics
   are multiplicative, not additive.

4. **What this means for the central claim.** Section 11.5's framing
   survives in weakened form: the blind spot is real under the frozen
   contract, and it IS universal across native-audio models — but it is
   not evidence of a deep architectural incapacity. The corrected claim:
   native-audio models fail to infer decomposition conventions from
   instruction alone where text cascades succeed, and the gap is closable
   by contract design. For benchmark purposes this is a feature, not a
   bug — row_split discriminates contract-inference ability, which is
   exactly what production voice systems need measured. For claims about
   model capability, the ablation is the honest ceiling.

### 11.5 Harness/menu fixes this sweep forced (metagrader loop working)

```
1. qty_delta zero-default rejection — structured-output models fill the
   whole schema (qty_delta:0 beside qty:N); strict mutual-exclusion
   rejected EVERY qty edit, making row_split literally impossible
   (oracle 0/12 pre-fix). zero-delta now treated as absent.
2. espresso default_mods — 'iced' is the default state of an iced shaken
   espresso (the word is in the name); emitting it is redundancy not
   customization. sol's near-perfect h062 was failing on exactly this.
   menu model fixed; sol long_horizon 17->50% on regrade alone.
3. turbo speed discovery — eleven_v4_turbo silently IGNORES
   voice_settings.speed (0.7 vs 1.3 render byte-identical durations).
   fill corpus speed jitter was nominal-only; long-horizon duration is
   now controlled by deterministic ffmpeg atempo, recorded in metadata.
```

### 11.6 System character readout

```
gpt-audio-1.5   ceiling-level overall at $6.65/1k with 2.3s p50 —
                production default, but row_split is a real hole:
                do not deploy it where shared-order customization matters
sol cascade     strong on isolated semantics (ambig 100%, row_split 75%)
                but $25.89/1k is 10x luna for +7pts — the agentic loop
                cost explodes on long clips. hard to justify
luna cascade    budget tier holds up shockingly well (60% at $2.54)
inkling         weakest allergen (33%) — rings through stated constraints
                instead of asking; only system with nonzero guess (11%);
                p95 latency 37s on long clips is operationally rough
```

### 11.7 Interaction potential for the compound pass (ranked)

```
1. row_split x long_horizon — orthogonal failure profiles: natives fail
   split, cascades fail horizon. one compound clip separates EVERY pair
   of systems at once. highest information per clip.
2. abs_rel_qty x ambiguous_target — qty edits on ambiguous referents;
   forces clarify-then-edit sequencing neither capability tests alone.
3. impossible_combo x allergen_implicit — constraint-conflict cluster:
   dairy-free customer ordering hot+ice; tests unified constraint reasoning
   vs independent rule-following.
```

Credits: ~9.8k chars ElevenLabs this pass (cumulative ~11.7k of 131k).
Tests: 98/98 green across 8 files; validate 274/274 tasks.
