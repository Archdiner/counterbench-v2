# Fill voice design — v2-stratified-15

Voice is a **controlled experimental variable** in CounterBench v2, not noise.
Every fill clip tags its full voice provenance in `task.json.metadata` so
analysis can stratify accuracy by accent group, gender, age, and TTS settings.

## Pool strata (15 voices)

```
accent_group    voice    gender  age          accent      source   rationale
north_american  Sarah    F       young        american    premade  baseline majority dialect
north_american  Jessica  F       young        american    premade  ""
north_american  Matilda  F       middle_aged  american    premade  age coverage
north_american  Roger    M       middle_aged  american    premade  ""
north_american  Bill     M       old          american    premade  only 'old' stratum available
british         Alice    F       middle_aged  british     premade  r1/r4 venue realism (qahwah)
british         George   M       middle_aged  british     premade  ""
australian      Charlie  M       young        australian  premade  commonwealth variety
south_asian     Priya    F       young        indian      library  accented-English hard case
south_asian     Samar    M       young        indian      library  ""
south_asian     Suri     M       young        madurai     library  Tamil-accented English
east_asian      Lumi     F       young        seoul       library  Korean-accented English
east_asian      Jin      M       young        seoul       library  ""
east_asian      Lia      F       middle_aged  japanese    library  purpose-built accented-English voice
east_asian      Sota     M       middle_aged  kanto       library  Japanese-accented English
```

Weighting rationale: 7/15 non-native-accented English (south+east asian)
because accent robustness is a core research question for voice ordering;
5/15 north-american baseline; 3/15 commonwealth. Gender 7F/8M — balance
constrained by library availability within accent strata.

## Assignment invariants (auditable)

```
1. exact balance     each voice EXACTLY 2x per regime (15 x 2 = 30),
                     exactly 10x corpus-wide — voice x regime orthogonal
2. permutation       within each regime, voices assigned by seeded shuffle
                     of the voice cycle over id-sorted scripts — voice
                     orthogonal to menu, event tag, script position
3. per-regime seeds  permutation seed differs per regime — no positional
                     aliasing across regimes
4. jitter orthogonal stability (0.35..0.65) and speed (0.92..1.12) derive
                     from hash(script_id) ALONE — independent of voice,
                     so settings cannot confound voice strata
5. stratum fallback  verify-retry escalation stays within the same
                     accent_group — retries never skew the distribution;
                     voice_fallback=True tagged when it happens
```

Audit table: `dataset/masters/voice_assignments.json` (regenerated each run).
