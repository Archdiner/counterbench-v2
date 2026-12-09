# CounterBench v2 - Tier 2 Causal Ablation Report

Generated from `results/tier2_summary.json` (computed artifact - no hardcoded numbers).
Raw traces: `results/ablations/<exp>/<system>.jsonl`. Scorer: Tier 1 `exact_state` /
`exact_strict` with `max_events=25`. Budget: hard cap $5.00 - actual spend ≈ **$1.10**
(hosted API ≈ $0.94 + Akash a100 box $0.16 billed, zero open leases at teardown).

Three questions, three experiments:

```
exp1  acoustic tax vs reasoning ceiling    offline decomposition (matched-backbone oracles)
exp2  row_split: affordance gap or planning failure?   C0 vs C1_oneshot vs C2_split_tool
exp3  abs_rel_qty parse-error inflation    qty/qty_delta mutex vs split qty tools
```

---

## exp1 - Error decomposition: `Total Error = Oracle Error + Acoustic/STT Tax`

The cascade LLM itself is run on clean gold transcripts (identical system prompt,
identical tool schema, STT bypassed). The exactness gap between that matched text-oracle
and the audio cascade exposes the acoustic cost; the oracle's own error is the
reasoning ceiling. Paired McNemar, two-sided.

Two quantities are reported separately because they answer different questions:

```
gross acoustic regression   oracle passes lost in the cascade arm (a-only
                            discordant pairs / n). One-directional damage.
net delta                   oracle exact minus cascade exact ((a-only minus
                            b-only) / n). Net of rare cases where noise
                            accidentally helps the cascade.
```

### hard split (n=72)

```
backbone   cascade   oracle   gross regr.   net delta   oracle error   McNemar p   discordant
──────────────────────────────────────────────────────────────────────────────────────────────
sol         66.7%     70.8%     4.2% (3/72)    -4.2pt        29.2pt       0.250 ns    [3, 0]
luna        59.7%     75.0%    18.1% (13/72)  -15.3pt        25.0pt       0.0074 ★    [13, 2]
```

sol: 3 oracle passes lost, 0 gained in cascade, so gross regression and net delta
coincide at -4.2pt. luna: 13 oracle passes lost against 2 cascade-only passes,
so the 18.1% gross regression nets to -15.3pt; exact McNemar p = 0.0074.

### fill split (n=149)

```
backbone   cascade   oracle   gross regr.    net delta   oracle error   McNemar p   discordant
──────────────────────────────────────────────────────────────────────────────────────────────
sol         96.0%     97.3%     2.7% (4/149)    -1.3pt        2.7pt        0.688 ns    [4, 2]
luna        89.3%     93.3%     6.7% (10/149)   -4.0pt        6.7pt        0.180 ns    [10, 4]
```

### Where the tax lives

```
                long_horizon (n=12)          fill acoustic tax by noise regime
                oracle  cascade   tax        R0    R1    R2    R3    R4
sol              50%     50%      0pt        0pt   0pt   0pt  10pt   3pt
luna             67%     58%      8pt        3pt   0pt   7pt  14pt  10pt
```

**Findings.**

1. **The acoustic tax is backbone-dependent and asymmetric.** sol loses almost
   nothing (gross 4.2%, net -4.2pt, ns); luna loses 13 of 72 oracle passes in the
   cascade arm (gross 18.1%, net -15.3pt, exact McNemar p = 0.0074). The
   difference between cascade systems is not primarily their LLMs - it is how much
   each LLM tolerates degraded STT input.
2. **long_horizon failure is a reasoning ceiling, not acoustics.** sol: oracle and
   cascade both sit at 50% - zero acoustic tax on the hardest capability. The model
   that cannot plan multi-event edits in text cannot plan them in audio either.
   This validates long_horizon as measuring genuine sequential-edit planning.
3. **What little acoustic tax exists concentrates in noise.** sol's fill tax is 0pt
   in R0–R2 and 10pt in R3; luna's is spread across R2–R4. Clean-audio performance is
   essentially at ceiling for strong cascades - the benchmark's noise regimes are
   what separate systems.

---

## exp2 - row_split: affordance gap or planning failure?

17 tasks: 12 hard row_split + 5 fill tasks (the fill family is substitution-flavored;
it acts as a transfer control). Arms: **C0** frozen contract (published board),
**C1** one worked example in the system prompt (byte-identical to the §11.9 prompt
committed in 61765d5 - archived traces reused), **C2** deterministic
`split_line(line_index, split_qty, add_mods, remove_mods)` tool, schema descriptions
at parity with `update_item` - no special hints.

### 3×3 matrix - hard row_split exact% (n=12 per cell)

```
               C0      C1_oneshot    C2_split_tool
──────────────────────────────────────────────────
gpt-audio-1.5   8.3        58.3          50.0
sol-cascade    75.0        75.0          75.0     (already at ceiling)
gemma4-e4b      0.0        50.0          50.0
```

### fill substitution control (n=5 per cell)

```
               C0      C1      C2          parse errors: zero in every cell
──────────────────────────────────────────────────
gpt-audio-1.5   0.0     0.0     0.0
sol-cascade   100.0   100.0   100.0
gemma4-e4b      0.0     0.0     0.0
```

### Per-task noise gradient (gpt-audio-1.5, hard12)

```
regime        R0          R1          R2          R3          R4
tasks       h001 h006   h002 h007   h003 h008   h004 h009   h005 h010
C0           ✗   ✗      ✗   ✗      ✗   ✗      ✗   ✓      ✗   ✗
C1           ✓   ✓      ✓   ✓      ✗   ✗      ✗   ✓      ✓   ✗
C2           ✗   ✓      ✓   ✓      ✗   ✗      ✗   ✗      ✓   ✓
                              (+ h011-r0 ✓/✓/✓, h012-r1 ✗/✗/✗)
```

Clean/near-clean audio (R0–R1) is almost fully solved by either affordance;
R2–R3 resist both. The residual failure is acoustic degradation of the quantity
structure, not the edit planning itself.

### C2 polarity-inversion audit (every `split_line` call inspected)

```
system          calls   correct add_mods   inverted remove_mods:[no_*]   ingredient-removal confusion
gpt-audio-1.5    13          8                      5 (38%)                       0
sol-cascade      11         10                      1                             0
gemma4-e4b       12          8                      0                             4 (33%)
```

Two distinct inversion flavors: gpt-audio passes `remove_mods:["no_onions"]` on the
split line (the split-off unit has no onions to remove - polarity inversion);
gemma instead passes `remove_mods:["onions"]` (treating "no onions" as removal of a
base ingredient rather than a negative modifier). Same conceptual failure, different
surface form. The tool removes the mechanical barrier but not the semantic one:
models still must map negation onto the modifier ontology.

**Finding.** row_split under the frozen contract is substantially an **affordance
gap, not an architectural incapacity** - one worked example lifts gpt-audio 8→58%
and gemma4-e4b 0→50%, and a structural tool achieves the same. But the affordance
is not free: §11.9 documented the impossible_combo regression under C1 (models
become more willing to restructure, less willing to clarify), and the C2 inversion
audit shows semantic negation-mapping errors persist even with perfect mechanics.
The blind spot is real under the frozen contract and closable by contract design -
a benchmark feature measuring interface sensitivity, not a capability ceiling.

---

## exp3 - abs_rel_qty: how much does the qty/qty_delta mutex inflate parse errors?

12 hard tasks. Baseline C0: `update_item` with mutually exclusive `qty` / `qty_delta`.
Ablation: split into `set_item_qty(line_index, qty)` and
`adjust_item_qty(line_index, qty_delta)`; `update_item` retains modifier edits only.

```
system          C0 exact% / parse errors     qty_tools exact% / parse errors
──────────────────────────────────────────────────────────────────────────
sol-cascade          58.3 / 31                     83.3 / 0      (+25.0pt)
sol-oracle           66.7 / 42                    100.0 / 0      (+33.3pt)
luna-oracle          91.7 /  7                    100.0 / 0      (+8.3pt)
gemma4-e4b           83.3 /  0                     91.7 / 0      (+8.3pt)
gemma4-e2b           75.0 /  1                     91.7 / 0      (+16.7pt)
lfm3-2b              41.7 /  0                     50.0 / 0      (+8.3pt)
```

**Smoking gun:** 100% of C0 abs_rel_qty parse errors are the mutex rejection -
models fill both `qty` and `qty_delta` in one call. Under the split schema, parse
errors drop to zero across every system, including the worst open model.

**Findings.**

1. The mutex was measuring **schema friction, not quantity reasoning**. Both oracles
   hit 100% with the split tools - the reasoning was never the bottleneck.
2. **Hosted systems were hurt most** (sol cascade +25pt). Their training makes them
   helpful: they emit both the absolute target and the relative delta they computed
   it from. The mutex punished exactly the behavior careful reasoning produces.
3. Open weights improve uniformly (+8.3 to +16.7pt) despite starting near zero parse
   errors - their C0 failures were partly mutex rejections absorbed as wrong carts
   and partly genuine, and the cleaner action space helps either way.
4. Recommendation adopted for v2.1: split qty tools become the default contract.
   abs_rel_qty v2.0 numbers should be read as "exactness under adversarial schema
   friction" - a legitimate measurement, but of interface robustness, not arithmetic.

---

## Cross-experiment synthesis

```
claim                                   evidence                          verdict
──────────────────────────────────────────────────────────────────────────────────
cascade gaps are mostly acoustic        sol net -4.2pt ns vs luna gross    backbone-dependent,
                                        18.1% / net -15.3pt ★                not universal
long_horizon measures planning          sol oracle=cascade=50%, tax 0pt    ✓ validated
row_split is an affordance gap          C1/C2 lift both audio-native and   ✓ for the models
                                        open weights 0-8% → 50-58%           that failed at C0
negation semantics are the residue      38%/33% polarity inversions in C2  ✓ real, mechanism-
                                                                           independent
abs_rel_qty parse errors are artifact   100% mutex rejections; split       ✓ confirmed,
                                           schema → 0 errors, +8-33pt        schema inflation
```

**Methodological bottom line for v2.x readers.** Two of the sharpest hard-split
gaps are interface measurements in disguise: `abs_rel_qty` is dominated by the
qty/qty_delta schema mutex (exp3: removing it sends parse errors to zero and lifts
every system +8 to +33pt), and `row_split` is dominated by prompt affordance
(exp2: one worked example lifts failing systems from 0-8% to 50-58%). Controlling
for both isolates what is genuinely hard: `long_horizon` working memory (sol shows
zero acoustic tax, oracle and cascade both at 50%), negation-modifier polarity
(the C2 inversion trap persists across model classes even with perfect tool
mechanics), and LLM-dependent ASR error recovery (the exp1 asymmetry: identical
noise input costs one backbone nothing and the other 15.3pt net). Consumers
comparing systems should read capability cells through this decomposition rather
than as raw leaderboard gaps.
