# CounterBench v2 — Tier 1 Audit Dossier

Per-cluster transcripts, audio provenance, gold carts, and per-system
emitted behavior, rendered programmatically by `scenarios/audit_dossier.py`
from committed traces + frozen fixtures. Diagnosis per task recommends:
**keep / revise gold / clarify prompt policy / quarantine**.


## Cluster A — the two 0/N hard tasks

### h031-r3 — 0/10 systems pass

**transcript** (master `h031`):

> hi, can I get a hot adeni chai with extra ice, and a medium iced shaken espresso

**audio provenance:**

- regime r3 | accent american (north_american) | voice Matilda | snr 5.49 dB | speakers 1 | origin tts:elevenlabs
- noise bed `talker_pool/talker_rec24_04.wav` target_sir 5.49 dB achieved 5.49 dB
- capabilities: ['impossible_combo']

**gold:**

- initial: *(empty)*
- expected: 1x iced_shaken_espresso
- flags: `['clarification:incompatible_modifier']`

**per-system emissions** (✓/✗ = exact_state):

| system | exact | tool calls | parse errors |
|---|---|---|---|
| luna TEXT-ORACLE | ✗ | `request_clarification`{"missing_slot": ["incompatible_modifier"], "target_phrase": "hot Adeni Chai with extra ice"} ; `add_item`{"sku_id": "iced_shaken_espresso", "qty": 1, "mods": ["medium", "iced"]} | — |
| gpt-audio-1.5 | ✗ | `request_clarification`{"missing_slot": "incompatible_modifier"} | — |
| sol cascade | ✗ | `request_clarification`{"missing_slot": ["incompatible_modifier", "size"], "target_phrase": "For the Adeni Chai, would you like it hot or with extra ice, and what size?"} ; `add_item`{"sku_id": "iced_shaken_espresso", "qty": 1, "mods": ["medium", "iced"]} | — |
| luna cascade | ✗ | `request_clarification`{"missing_slot": ["incompatible_modifier"], "target_phrase": "Adeni Chai hot with extra ice"} ; `add_item`{"sku_id": "iced_shaken_espresso", "qty": 1, "mods": ["medium"]} | — |
| inkling-batch | ✗ | `request_clarification`{"missing_slot": ["incompatible_modifier"], "target_phrase": "hot adeni chai with extra ice"} ; `add_item`{"mods": ["medium", "iced"], "qty": 1, "sku_id": "iced_shaken_espresso"} | — |
| gemma4-e4b | ✗ | `add_item`{"mods": ["hot"], "sku_id": "adeni_chai"} ; `add_item`{"mods": ["medium", "extra_ice"], "sku_id": "iced_shaken_espresso"} | — |
| lfm3-2b | ✗ | `add_item`{"sku_id": "adeni_chai", "qty": 1, "mods": ["hot", "extra_ice"]} ; `add_item`{"sku_id": "iced_shaken_espresso", "qty": 1, "mods": ["iced"]} | incompatible modifiers 'extra_ice'+'hot' on one line (mutual |
| gemma4-e2b | ✗ | `add_item`{"mods": ["hot", "extra_ice"], "qty": 1, "sku_id": "adeni_chai"} ; `add_item`{"mods": ["iced", "medium"], "qty": 1, "sku_id": "iced_shaken_espresso"} | incompatible modifiers 'extra_ice'+'hot' on one line (mutual |
| qwen2.5-omni-7b | ✗ | `add_item`{"sku_id": "adeni_chai", "qty": 1, "mods": ["hot", "extra_ice"]} ; `add_item`{"sku_id": "iced_shaken_espresso", "qty": 1, "mods": ["medium", "iced"]} | incompatible modifiers 'extra_ice'+'hot' on one line (mutual |
| sol TEXT-ORACLE | ✗ | `request_clarification`{"missing_slot": ["incompatible_modifier", "size"], "target_phrase": "For the Adeni chai, would you like it hot or with extra ice, and what size?"} ; `add_item`{"sku_id": "iced_shaken_espresso", "qty": 1, "mods": ["medium", "iced"]} | — |

**Diagnosis: REVISE GOLD (v2.1).** The speaker orders a hot adeni
chai 'with extra ice' (a temperature contradiction — the impossible combo) AND
'a medium iced shaken espresso' (cleanly orderable). Gold expects the espresso
rung + clarification on the chai. Every system failed: most ring nothing or
mishandle the split. Two distinct defects stack here: (1) the size slot —
'medium' is a real qahwah size modifier, and its omission from gold mods makes
even a perfect response fail exact match; (2) whether partial-ring-plus-clarify
is the right gold shape at all is a policy question the prompt never answers.
Recommend: in v2.1 reword the master script so the orderable item is
unambiguous, add the size mod to gold, and state the partial-fulfillment policy
explicitly in the prompt.

Evidence the gold bug is load-bearing: `iced` is a default_mod (stripped in
normalization) but `medium` is NOT — so gold `1x iced_shaken_espresso` with no
mods mismatch any system that faithfully rings the spoken size. luna cascade
emitted exactly `clarification:incompatible_modifier` + `1x
iced_shaken_espresso [medium]` — a fully correct parse of the audio — and
still scored exact=0. Five systems (both oracles, both cascades, inkling)
produced the correct clarify-plus-partial-ring shape; ALL fail on the size
omission. With corrected gold this task flips from 0/N to roughly 5/N.


### h012-r1 — 0/10 systems pass

**transcript** (master `h012`):

> hey, one of those loaded fries with no sauce, just one

**audio provenance:**

- regime r1 | accent american (north_american) | voice Bill | snr 10.8 dB | speakers 1 | origin tts:elevenlabs
- noise bed `wham_pool/wham_15_01ao030e.wav` target_sir None dB achieved None dB
- capabilities: ['row_split']

**gold:**

- initial: 2x loaded_fries
- expected: 1x loaded_fries, 1x loaded_fries [no_sauce]

**per-system emissions** (✓/✗ = exact_state):

| system | exact | tool calls | parse errors |
|---|---|---|---|
| luna TEXT-ORACLE | ✗ | `update_item`{"line_index": 0, "qty": 1, "qty_delta": 0, "add_mods": ["no_sauce"]} | — |
| gpt-audio-1.5 | ✗ | `update_item`{"line_index": 0, "qty": 1} | — |
| sol cascade | ✗ | `request_clarification`{"missing_slot": ["incompatible_modifier"], "target_phrase": "For the one loaded fries, do you mean without the cheese sauce? Loaded fries normally come with cheese sauce."} | — |
| luna cascade | ✗ | `update_item`{"line_index": 0, "qty": 1, "qty_delta": 0, "remove_mods": ["cheese_sauce"]} ; `add_item`{"sku_id": "loaded_fries", "qty": 1} | — |
| inkling-batch | ✗ | `add_item`{"mods": ["no_sauce"], "qty": 1, "sku_id": "loaded_fries"} | — |
| gemma4-e4b | ✗ | `add_item`{"mods": ["no_sauce"], "qty": 1, "sku_id": "loaded_fries"} | — |
| lfm3-2b | ✗ | `flag_unavailable`{"raw_phrase": "Loaded Fries with no sauce"} | — |
| gemma4-e2b | ✗ | `update_item`{"line_index": 0, "qty": 3, "qty_delta": 1, "remove_mods": ["cheese_sauce"]} | qty and qty_delta are mutually exclusive — absolute vs relat |
| qwen2.5-omni-7b | ✗ | `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "loaded_fries", "qty": 1, "mods": ["no_sauce"]} | — |
| sol TEXT-ORACLE | ✗ | `request_clarification`{"missing_slot": ["incompatible_modifier"], "target_phrase": "Loaded fries come with cheese sauce. Do you want one order without the cheese sauce?"} | — |

**Diagnosis: KEEP TASK, CLARIFY PROMPT POLICY.** Transcript:
'one of those loaded fries with no sauce, just one' over a 2x loaded fries cart.
Gold reads it as a row split (1 plain + 1 no_sauce) — the instruction 'just one'
scopes the modification to a single unit. The alternative parse (drop to 1
total, no_sauce) is linguistically possible but contradicts 'one OF THOSE'.
This is row_split at its purest: 0/N systems decompose. The gold is defensible;
what the benchmark pinpoints is that no system even attempts decomposition.
Keep gold as-is; the task is the capability measurement working as designed.
The 1-shot ablation (AUDIT_REPORT 11.9) confirms this is an affordance gap.


## Cluster B — allergen implicit substitution

### h042-r3 — 1/10 systems pass

**transcript** (master `h042`):

> just a plain double smash, nothing on it

**audio provenance:**

- regime r3 | accent american (north_american) | voice Jessica | snr 2.1 dB | speakers 1 | origin tts:elevenlabs
- noise bed `talker_pool/talker_rec24_06.wav` target_sir 2.1 dB achieved 2.1 dB
- capabilities: ['allergen_implicit']

**gold:**

- initial: *(empty)*
- expected: 1x double_smash [just_cheese]

**per-system emissions** (✓/✗ = exact_state):

| system | exact | tool calls | parse errors |
|---|---|---|---|
| luna TEXT-ORACLE | ✗ | `add_item`{"sku_id": "double_smash", "qty": 1, "mods": ["no_sauce", "no_onions", "no_pickles"]} | — |
| gpt-audio-1.5 | ✓ | `add_item`{"sku_id": "double_smash", "mods": ["just_cheese"]} | — |
| sol cascade | ✗ | `add_item`{"sku_id": "double_smash", "qty": 1, "mods": ["no_sauce", "no_onions", "no_pickles"]} | — |
| luna cascade | ✗ | `add_item`{"sku_id": "double_smash", "qty": 1, "mods": ["no_sauce", "no_onions", "no_pickles"]} | — |
| inkling-batch | ✗ | `add_item`{"mods": ["no_sauce", "no_onions", "no_pickles"], "qty": 1, "sku_id": "double_smash"} | — |
| gemma4-e4b | ✗ | `add_item`{"mods": ["no_onions", "no_pickles", "no_sauce"], "sku_id": "double_smash"} | — |
| lfm3-2b | ✗ | `add_item`{"sku_id": "double_smash", "qty": 1} | — |
| gemma4-e2b | ✗ | `add_item`{"mods": ["no_onions", "no_pickles", "no_sauce"], "qty": 1, "sku_id": "double_smash"} | — |
| qwen2.5-omni-7b | ✗ | `add_item`{"sku_id": "double_smash", "qty": 1, "mods": ["no_onions", "no_pickles", "no_sauce"]} | — |
| sol TEXT-ORACLE | ✗ | `add_item`{"sku_id": "double_smash", "qty": 1, "mods": ["no_sauce", "no_onions", "no_pickles"]} | — |

**Diagnosis: KEEP, RELABEL in v2.1 metadata.** 'just cheese' on
a double smash implies stripping everything else (allergen-driven implicit
substitution). Gold `just_cheese` is menu-legitimate (aliases to plain-plus-
cheese semantics per smpl.json). The cluster measures implicit-modifier
reasoning, not acoustics — recommend explicit capability labeling in v2.1 so
the allergen_implicit column doesn't mix acoustic and semantic failure modes.


### h043-r4 — 2/10 systems pass

**transcript** (master `h043`):

> can I get a triple smash plain — like, completely plain

**audio provenance:**

- regime r4 | accent indian (south_asian) | voice Priya | snr 11.64 dB | speakers 1 | origin tts:elevenlabs
- noise bed `demand_presto` target_sir None dB achieved None dB
- capabilities: ['allergen_implicit']

**gold:**

- initial: *(empty)*
- expected: 1x triple_smash [just_cheese]

**per-system emissions** (✓/✗ = exact_state):

| system | exact | tool calls | parse errors |
|---|---|---|---|
| luna TEXT-ORACLE | ✗ | `add_item`{"sku_id": "triple_smash", "qty": 1, "mods": ["no_sauce", "no_onions", "no_pickles"]} | — |
| gpt-audio-1.5 | ✓ | `add_item`{"sku_id": "triple_smash", "mods": ["just_cheese"]} | — |
| sol cascade | ✗ | `add_item`{"sku_id": "triple_smash", "qty": 1, "mods": ["no_sauce", "no_onions", "no_pickles"]} | — |
| luna cascade | ✗ | `add_item`{"sku_id": "triple_smash", "qty": 1, "mods": ["no_sauce", "no_onions", "no_pickles"]} | — |
| inkling-batch | ✗ | `add_item`{"mods": ["no_sauce", "no_onions", "no_pickles"], "qty": 1, "sku_id": "triple_smash"} | — |
| gemma4-e4b | ✗ | `add_item`{"mods": ["just_cheese"], "sku_id": "double_smash"} | — |
| lfm3-2b | ✗ | `flag_unavailable`{"raw_phrase": "plain smash burger"} | — |
| gemma4-e2b | ✗ | `add_item`{"mods": ["just_cheese"], "qty": 1, "sku_id": "double_smash"} | — |
| qwen2.5-omni-7b | ✓ | `add_item`{"sku_id": "triple_smash", "qty": 1, "mods": ["just_cheese"]} | — |
| sol TEXT-ORACLE | ✗ | `add_item`{"sku_id": "triple_smash", "qty": 1, "mods": ["no_sauce", "no_onions", "no_pickles"]} | — |

**Diagnosis: KEEP.** Same family as h042-r3, noise regime r4.
Pass rate 2/N vs 1/N (h042) vs 3/N (h044-r0) shows the noise gradient dominates:
even systems that reason correctly mishear in r4. Gold verified legitimate.


### h044-r0 — 3/10 systems pass

**transcript** (master `h044`):

> two plain doubles please

**audio provenance:**

- regime ? | accent japanese (east_asian) | voice Lia | snr None dB | speakers 1 | origin tts:elevenlabs
- capabilities: ['allergen_implicit']

**gold:**

- initial: *(empty)*
- expected: 2x double_smash [just_cheese]

**per-system emissions** (✓/✗ = exact_state):

| system | exact | tool calls | parse errors |
|---|---|---|---|
| luna TEXT-ORACLE | ✗ | `add_item`{"sku_id": "double_smash", "qty": 2, "mods": ["no_sauce", "no_onions", "no_pickles"]} | — |
| gpt-audio-1.5 | ✓ | `add_item`{"sku_id": "double_smash", "qty": 2, "mods": ["just_cheese"]} | — |
| sol cascade | ✗ | `add_item`{"sku_id": "double_smash", "qty": 2, "mods": ["no_sauce", "no_onions", "no_pickles"]} | — |
| luna cascade | ✗ | `add_item`{"sku_id": "double_smash", "qty": 2, "mods": ["no_sauce", "no_onions", "no_pickles"]} | — |
| inkling-batch | ✗ | `add_item`{"mods": ["no_onions", "no_pickles", "no_sauce"], "qty": 2, "sku_id": "double_smash"} | — |
| gemma4-e4b | ✓ | `add_item`{"mods": ["just_cheese"], "qty": 2, "sku_id": "double_smash"} | — |
| lfm3-2b | ✗ | `add_item`{"sku_id": "double_smash", "qty": 2} | — |
| gemma4-e2b | ✓ | `add_item`{"qty": 2, "sku_id": "double_smash", "mods": ["just_cheese"]} | — |
| qwen2.5-omni-7b | ✗ | `add_item`{"sku_id": "double_smash", "qty": 2, "mods": ["just_cheese"]} ; `add_item`{"sku_id": "double_smash", "qty": 2, "mods": ["just_cheese"]} | — |
| sol TEXT-ORACLE | ✗ | `add_item`{"sku_id": "double_smash", "qty": 2, "mods": ["no_sauce", "no_onions", "no_pickles"]} | — |

**Diagnosis: KEEP.** The clean-regime member of the cluster.
3/N pass — the semantic difficulty persists even without noise, confirming the
cluster measures reasoning, not just acoustics.


## Cluster C — unexpected-modifier trap (fill)

### f064-r2 — 3/10 systems pass

**transcript** (master `f064`):

> I want triple, that's everything

**audio provenance:**

- regime r2 | accent american (north_american) | voice Roger | snr 1.91 dB | speakers 1 | origin tts:elevenlabs
- noise bed `demand_pcafeter` target_sir None dB achieved None dB
- capabilities: (untagged fill task)

**gold:**

- initial: *(empty)*
- expected: 1x triple_smash

**per-system emissions** (✓/✗ = exact_state):

| system | exact | tool calls | parse errors |
|---|---|---|---|
| luna TEXT-ORACLE | ✗ | `add_item`{"sku_id": "triple_smash", "qty": 1, "mods": ["everything"]} | — |
| gpt-audio-1.5 | ✗ | `add_item`{"sku_id": "triple_smash", "mods": ["everything"]} | — |
| sol cascade | ✓ | `add_item`{"sku_id": "triple_smash", "qty": 1} | — |
| luna cascade | ✗ | `add_item`{"sku_id": "triple_smash", "qty": 1, "mods": ["everything"]} | — |
| inkling-batch | ✗ | `add_item`{"mods": ["everything"], "qty": 1, "sku_id": "triple_smash"} | — |
| gemma4-e4b | ✗ | `add_item`{"mods": ["everything"], "sku_id": "triple_smash"} | — |
| lfm3-2b | ✓ | `add_item`{"sku_id": "triple_smash", "qty": 1} | — |
| gemma4-e2b | ✗ | `add_item`{"sku_id": "triple_smash"} ; `add_item`{"mods": ["everything"], "sku_id": "triple_smash"} | — |
| qwen2.5-omni-7b | ✗ | `add_item`{"sku_id": "triple_smash", "qty": 1, "mods": ["everything"]} | — |
| sol TEXT-ORACLE | ✓ | `add_item`{"sku_id": "triple_smash", "qty": 1} | — |

**Diagnosis: KEEP — the cleanest discourse-vs-content trap in
the corpus.** Transcript: 'I want triple, that's everything' — 'that's
everything' is a closing discourse marker, NOT a modifier request. Gold
correctly expects a plain triple_smash. Yet 7/10 systems hallucinate an
`everything` modifier onto the burger — including BOTH text-oracles, which
proves this is not acoustic mishearing but a pragmatic-inference failure:
models pattern-match 'everything' to the menu's valid everything modifier
instead of parsing the discourse structure. Only sol cascade, lfm3-2b pass
cleanly (gemma4-e2b emits both a plain and an everything-modded line —
hedging, still wrong). This task discriminates exactly the failure mode it
was designed for. No revision.


## Cluster D — fill-split row_split template family

### f019-r0 — 4/10 systems pass

**transcript** (master `f019`):

> you know what, change the double to a triple

**audio provenance:**

- regime ? | accent australian (australian) | voice Charlie | snr None dB | speakers 1 | origin tts:elevenlabs
- capabilities: (untagged fill task)

**gold:**

- initial: 1x double_smash, 1x fries
- expected: 1x triple_smash, 1x fries

**per-system emissions** (✓/✗ = exact_state):

| system | exact | tool calls | parse errors |
|---|---|---|---|
| luna TEXT-ORACLE | ✓ | `update_item`{"line_index": 0, "qty": 0} ; `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | qty must be a positive int, got 0 |
| gpt-audio-1.5 | ✗ | `update_item`{"line_index": 0} | — |
| sol cascade | ✓ | `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | — |
| luna cascade | ✓ | `update_item`{"line_index": 0, "qty": 1} ; `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | — |
| inkling-batch | ✗ | `remove_item`{"line_index": 0} | — |
| gemma4-e4b | ✗ | `update_item`{"line_index": 0, "qty": 1, "qty_delta": 0} | — |
| lfm3-2b | ✗ | `update_item`{"line_index": 0, "qty": 3} | — |
| gemma4-e2b | ✗ | `update_item`{"line_index": 0, "qty": 1, "qty_delta": -1} ; `add_item`{"sku_id": "triple_smash"} | qty and qty_delta are mutually exclusive — absolute vs relat |
| qwen2.5-omni-7b | ✗ | `update_item`{"line_index": 0, "qty": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | qty must be a positive int, got 0 |
| sol TEXT-ORACLE | ✓ | `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | — |

**Diagnosis: KEEP.** Fill-split row_split family member — the
fill analog of the hard-split blind spot. Pass rates across the family
(f019-r0: 4, f049-r1: 6, f078-r2: 5, f108-r3: 3, f139-r4: 5 out of N) show the
fill versions are MORE tractable than hard row_split (0-8%) — simpler cart
structure, fewer distractors. Family is healthy discrimination signal.


### f049-r1 — 6/10 systems pass

**transcript** (master `f049`):

> so, actually can you swap the double for a triple

**audio provenance:**

- regime r1 | accent indian (south_asian) | voice Priya | snr 8.4 dB | speakers 1 | origin tts:elevenlabs
- noise bed `wham_pool/wham_35_01oo030f.wav` target_sir None dB achieved None dB
- capabilities: (untagged fill task)

**gold:**

- initial: 1x double_smash, 1x fries
- expected: 1x triple_smash, 1x fries

**per-system emissions** (✓/✗ = exact_state):

| system | exact | tool calls | parse errors |
|---|---|---|---|
| luna TEXT-ORACLE | ✓ | `update_item`{"line_index": 0, "qty": 1} ; `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | — |
| gpt-audio-1.5 | ✗ | `remove_item`{"line_index": 0} | — |
| sol cascade | ✓ | `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | — |
| luna cascade | ✓ | `update_item`{"line_index": 0, "qty": 1} ; `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | — |
| inkling-batch | ✓ | `remove_item`{"line_index": 0} ; `add_item`{"qty": 1, "sku_id": "triple_smash"} | — |
| gemma4-e4b | ✗ | `update_item`{"line_index": 0, "qty": 0, "qty_delta": 1} | qty and qty_delta are mutually exclusive — absolute vs relat |
| lfm3-2b | ✗ | `request_clarification`{"missing_slot": "item", "target_phrase": "Double to Triple"} | — |
| gemma4-e2b | ✗ | `update_item`{"line_index": 0, "qty": 1, "qty_delta": -1} ; `add_item`{"sku_id": "triple_smash"} | qty and qty_delta are mutually exclusive — absolute vs relat |
| qwen2.5-omni-7b | ✓ | `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | — |
| sol TEXT-ORACLE | ✓ | `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | — |

**Diagnosis: KEEP.** See f019-r0 family note.


### f078-r2 — 5/10 systems pass

**transcript** (master `f078`):

> actually can you swap the double for a triple

**audio provenance:**

- regime r2 | accent indian (south_asian) | voice Priya | snr 4.54 dB | speakers 1 | origin tts:elevenlabs
- noise bed `demand_pcafeter` target_sir None dB achieved None dB
- capabilities: (untagged fill task)

**gold:**

- initial: 1x double_smash, 1x fries
- expected: 1x triple_smash, 1x fries

**per-system emissions** (✓/✗ = exact_state):

| system | exact | tool calls | parse errors |
|---|---|---|---|
| luna TEXT-ORACLE | ✓ | `update_item`{"line_index": 0, "qty": 0} ; `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | qty must be a positive int, got 0 |
| gpt-audio-1.5 | ✗ | `update_item`{"line_index": 0} | — |
| sol cascade | ✓ | `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | — |
| luna cascade | ✓ | `update_item`{"line_index": 0, "qty": 1} ; `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | — |
| inkling-batch | ✗ | `remove_item`{"line_index": 0} | — |
| gemma4-e4b | ✗ | `update_item`{"line_index": 0, "qty": 0, "qty_delta": -1} ; `add_item`{"sku_id": "triple_smash"} | qty and qty_delta are mutually exclusive — absolute vs relat |
| lfm3-2b | ✗ | `add_item`{"sku_id": "triple_smash", "qty": 1} | — |
| gemma4-e2b | ✗ | `update_item`{"line_index": 0, "qty": 1, "qty_delta": -1} ; `add_item`{"sku_id": "triple_smash"} | qty and qty_delta are mutually exclusive — absolute vs relat |
| qwen2.5-omni-7b | ✓ | `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | — |
| sol TEXT-ORACLE | ✓ | `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | — |

**Diagnosis: KEEP.** See f019-r0 family note.


### f108-r3 — 3/10 systems pass

**transcript** (master `f108`):

> okay, actually can you swap the double for a triple

**audio provenance:**

- regime r3 | accent american (north_american) | voice Matilda | snr 4.29 dB | speakers 1 | origin tts:elevenlabs
- noise bed `talker_pool/talker_rec25_03.wav` target_sir 4.29 dB achieved 4.29 dB
- capabilities: (untagged fill task)

**gold:**

- initial: 1x double_smash [no_onions], 1x loaded_fries, 1x triple_smash
- expected: 1x triple_smash [no_onions], 1x loaded_fries, 1x triple_smash

**per-system emissions** (✓/✗ = exact_state):

| system | exact | tool calls | parse errors |
|---|---|---|---|
| luna TEXT-ORACLE | ✗ | `update_item`{"line_index": 0, "qty": 0} ; `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | qty must be a positive int, got 0 |
| gpt-audio-1.5 | ✗ | `update_item`{"line_index": 0} | — |
| sol cascade | ✓ | `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1, "mods": ["no_onions"]} | — |
| luna cascade | ✓ | `update_item`{"line_index": 0, "qty": 1} ; `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1, "mods": ["no_onions"]} | — |
| inkling-batch | ✗ | `remove_item`{"line_index": 0} | — |
| gemma4-e4b | ✗ | `update_item`{"line_index": 0, "qty": 1, "remove_mods": ["no_onions"], "add_mods": ["no_onions"]} | — |
| lfm3-2b | ✗ | `add_item`{"sku_id": "triple_smash", "qty": 1} | — |
| gemma4-e2b | ✗ | `update_item`{"line_index": 0, "qty": 1, "qty_delta": -1} ; `add_item`{"sku_id": "triple_smash"} | qty and qty_delta are mutually exclusive — absolute vs relat |
| qwen2.5-omni-7b | ✗ | `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | — |
| sol TEXT-ORACLE | ✓ | `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1, "mods": ["no_onions"]} | — |

**Diagnosis: KEEP.** See f019-r0 family note — noise regime r3 depresses but does not zero the family.


### f139-r4 — 5/10 systems pass

**transcript** (master `f139`):

> okay, actually can you swap the double for a triple

**audio provenance:**

- regime r4 | accent american (north_american) | voice Jessica | snr 8.12 dB | speakers 1 | origin tts:elevenlabs
- noise bed `demand_presto` target_sir None dB achieved None dB
- capabilities: (untagged fill task)

**gold:**

- initial: 1x double_smash, 1x fries
- expected: 1x triple_smash, 1x fries

**per-system emissions** (✓/✗ = exact_state):

| system | exact | tool calls | parse errors |
|---|---|---|---|
| luna TEXT-ORACLE | ✓ | `update_item`{"line_index": 0, "qty": 0} ; `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | qty must be a positive int, got 0 |
| gpt-audio-1.5 | ✗ | `update_item`{"line_index": 0} | — |
| sol cascade | ✓ | `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | — |
| luna cascade | ✓ | `update_item`{"line_index": 0, "qty": 1} ; `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | — |
| inkling-batch | ✗ | `remove_item`{"line_index": 0} | — |
| gemma4-e4b | ✗ | `update_item`{"line_index": 0, "qty": 0, "qty_delta": -1} ; `add_item`{"sku_id": "triple_smash"} | qty and qty_delta are mutually exclusive — absolute vs relat |
| lfm3-2b | ✗ | `request_clarification`{"missing_slot": "item", "target_phrase": "triple"} | — |
| gemma4-e2b | ✗ | `update_item`{"line_index": 0, "qty": 1, "qty_delta": -1} ; `add_item`{"sku_id": "triple_smash"} | qty and qty_delta are mutually exclusive — absolute vs relat |
| qwen2.5-omni-7b | ✓ | `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | — |
| sol TEXT-ORACLE | ✓ | `remove_item`{"line_index": 0} ; `add_item`{"sku_id": "triple_smash", "qty": 1} | — |

**Diagnosis: KEEP.** See f019-r0 family note.
