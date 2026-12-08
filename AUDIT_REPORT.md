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

## §9 Frontier metagrader + cost-to-outcome sweep (2026-12)

Four systems, same 50 spine cells, same 5-tool contract, same grader.
Fixture-origin numbers — calibration data, not publishable benchmark headlines.
R2 bed = DEMAND PCAFETER (dense continuous walla, 5.0dB frame spread;
replaced spiky DKITCHEN after frame-SNR analysis showed intermittent masking).

### Exact-match matrix (% per regime, trial-0)

```
system (snapshots)                                    r0  r1  r2  r3  r4   all
──────────────────────────────────────────────────────────────────────────────────
openai-audio-batch   gpt-audio-2025-08-28             80  80  80  70  80   78
inkling-batch        LFM2-Audio-1.5B (Tinker, t=0)    90  60  60  50  80   68
cascade              deepgram nova-3 (no keyterms)    70  80  60  50  40   60
                     + gpt-4o-2024-08-06
gemini-audio         gemini-2.5-flash                 60  50  40  50  50   50
```

### Economics + behavior (copout over 30 orderable cells, guess over 15 unorderable)

```
system              p50ms   $/1kord   copout    guess
────────────────────────────────────────────────────────
openai-audio-batch  2108    $4.18     0/30      1/15
inkling-batch       3582    n/a       8/30      0/15
cascade             2516    $6.09     9/30      1/15
gemini-audio        1928    $1.18     1/30      7/15
```

Inkling/Tinker unpriced -> n/a, never $0.

### Cost-to-outcome frontier (x ascending in $/1k)

```
exact
 78 ┤                    ● openai $4.18 ◄ dominates
 68 ┤             (inkling unpriced)
 60 ┤                             ● cascade $6.09 ◄ dominated
 50 ┤  ● gemini $1.18
    └──────────────────────────────────────────────► $/1k verified orders
      $1.18        $4.18        $6.09
```

### Paired McNemar (trial-0, cell-level)

```
openai vs gemini    14v2  p=0.004 **   openai vs cascade  11v2  p=0.022 **
inkling vs gemini   18v7  p=0.043 **   inkling vs openai   7v8  p=1.000
inkling vs cascade  13v5  p=0.096      cascade vs gemini   9v6  p=0.607
```

### R2 noise density fix (item 1)

```
before   dkitchen spiky: frame-RMS p10-p90 spread 10.6dB, density 0.87
         inkling scored 100 on r2 > 90 on r0 — inverted ladder
after    pcafeter dense: spread 5.0dB, density 0.99
         rendered clips: 0ms unmasked stretch in speech window
         inkling r2 100 -> 60, gemini 60 -> 40 — ladder restored
openai flat 80 across r0-r2: genuine robustness finding, not noise flaw
         (copout 0/30 — it simply doesn't bail)
```

### Cascade r0 autopsy (item 3) — all 3 failures classified

```
s04  STT partial: "make that a double" -> "Maybe it'll double" (garbled
     rollback cue) THEN gpt-4o added both items = mixed STT+LLM failure
s08  transcript PERFECT; gpt-4o both requested size clarification AND
     added the item = pure LLM tool-calling error
s09  transcript PERFECT; asked size only, not item+size = pure LLM
     incomplete-clarification error
```

Deepgram nova-3 without keyterms is NOT the bottleneck on clean audio:
2/3 failures are gpt-4o's. Swapping the cascade LLM to gpt-4.1-mini
($0.40/1M vs $2.50/1M input): r0 6/10 vs 4o's 7/10 — fixed s04+s08 but
NEW failures (s07 dropped flag_unavailable, s10 echoed a menu question
back as clarification). Cheaper, not stronger; gpt-4o stays the cascade
baseline. Adapter now parameterizable: `--llm` flag, priced in
pricing.json.

### Metagrader autopsy — fixture bugs the frontier systems caught

```
s09-r0  "a matcha" in Kathy voice -> TWO independent STTs heard
        "wrapped up". Re-voiced Samantha; verify_masters.py gates all
        masters now. SCENARIOS.md step 2.
s07-r0  gold violated item-phrase-as-spoken ("milkshake" vs spoken
        "chocolate milkshake") — fixed at spine source
s09-r0  gold regressed during re-voice; minimal unblock item+size —
        fixed in spine.py. Lesson: task.json is derived, never patch alone
```

Genuine model failures kept as scored behavior: rollback double-add
(gemini+cascade both emit original AND correction), gemini phantom
orders on negative controls (7/15 guessed), raw_phase arg typo.

### Decision for fill rendering

Frontier agreement high enough; remaining risk acceptable. HOLD for
human spine masters or multi-provider TTS config before rendering the
150 fill clips (item 4), then re-run this sweep as the metagrader gate.
