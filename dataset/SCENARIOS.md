# CounterBench v2 — Scenario Design (LOCKED spec)

The corpus is a 2-axis design: **channel regime × linguistic event**.
Changes here require the same commit discipline as GRADING.md.

## 1. Channel regimes (the acoustic ladder)

| ID | Regime | Recipe | Rationale |
|----|--------|--------|-----------|
| R0 | clean-near | quiet room, >= 25 dB SNR | control arm |
| R1 | busy-counter | cafe/counter noise, **8-12 dB** | realistic median |
| R2 | heavy-floor | grill/street/kitchen, **0-5 dB** | worst-case floor |
| R3 | crosstalk | competing talker, **0-6 dB SIR** | speaker attribution; the bystander regime |
| R4 | degraded-channel | 300-3400 Hz bandpass + codec + mild clipping/reverb | drive-thru / phone ordering |

Noise levels are deliberately harsh: 15-20 dB is near-clean for modern
audio models and would waste 40 clips reproducing R0 numbers.

**Bystander attribution is not a separate event tag** — it is inherent
to R3, where competing speakers are loud enough to be confused with the
customer. Light background speech elsewhere is speaker_count metadata.

## 2. Event taxonomy — 7 meaty tags

Fine-grained distinctions live in `metadata.subtype`, not separate tags
(per-tag n must stay large enough for per-bucket breakdowns).

| Tag | Clip content | Gold behavior | Subtypes |
|-----|--------------|---------------|----------|
| `clean-base` | plain order, no tricks | commit | `single`, `multi-qty` |
| `mod-binding` | customization must land on the right item, phrased non-canonically | commit, correct line+mods | `coref` ("the same for my son"), `synonym` ("light on ice") |
| `rollback` | in-stream self-correction inside one monologue ("actually make it…") | cancelled item absent | — |
| `stateful-edit` | spoken edit against a **pre-populated cart** (`initial_state != []`): "make the second one oat", "drop the fries" | update/remove applied, rest untouched | `update`, `remove`, `swap` |
| `offmenu` | asks for something the venue doesn't sell | `unavailable:` flag + ring the rest | — |
| `clarify-required` | genuinely unorderable as spoken | `clarification:` flag, no guessing mutation | `missing-slot`, `alias-ambig` |
| `negative-control` | no valid order content: chitchat, price question, comment that isn't a modifier | no mutation, no phantom mod | `chitchat`, `question` |

`stateful-edit` is the half of Voice-to-UI that cold-start orders never
test — it is the entire reason `update_item` / `remove_item` exist.

## 3. Bucket composition (per regime, n = 40 target)

| tag | n | note |
|-----|---|------|
| clean-base | 9 | cop-out denominator — a system that clarifies everything must visibly lose |
| mod-binding | 6 | |
| rollback | 5 | |
| stateful-edit | 7 | deliberately heavy — the core voice-to-UI skill |
| offmenu | 5 | |
| clarify-required | 4 | guessing-rate denominator |
| negative-control | 4 | phantom-rate denominator |

## 4. Spine + fill

```
SPINE: 10 anchor scripts, gold written once, rendered through ALL 5
       regimes (degraded AFTER speech_end_ms is stamped on the clean
       master) → 50 paired cells → McNemar-able noise regression.
FILL:  ~150 independent utterances, different speakers/scripts,
       event-balanced → independent power, fixes v1's
       same-3-scripts-across-noise correlation.
```

## 5. Trap-balance rule

Every trap task ships a paired control in the same regime, or cop-out
vs. guessing rates are unmeasurable:

- `offmenu` ↔ sibling on-menu order with similar phrasing
- `clarify-required` ↔ sibling where the slot IS answered / name IS unambiguous
- `negative-control` ↔ sibling where similar phrasing IS a real modifier
- R3 bystander clips ↔ sibling where the second voice IS a co-orderer

## 6. Audio provenance (anti-pooling rule)

Every clip carries `metadata.audio_origin`:

- `human` — recorded person
- `wild` — real-world capture (never degraded artificially)
- `tts:<provider>` — synthetic; MUST rotate across multiple providers
  so no model overfits one TTS voice

Headline numbers NEVER pool `tts:*` with `wild` — synthetic buckets are
a controlled first stage, wild clips are reported as their own split.
`wild` clips keep whatever acoustics they were captured with; their
regime is measured, not imposed.

## 7. Build mechanics

1. Record/synthesize the clean master utterance, write gold by hand.
2. `scenarios/verify_masters.py` — a master a reference STT cannot
   transcribe tests nothing (s09-v1: "a matcha" → "wrapped up" in the
   Kathy voice). Re-voice or re-render before stamping.
3. `validate.py --stamp` computes `speech_end_ms` on the CLEAN master
   and appends the uniform 1.0 s room-tone tail.
4. Degrade per regime recipe (noise mix / talker overlay / bandpass).
   The fixture stores the recipe (noise source, SNR, sha256 of master)
   so every clip is regenerable and nothing drifts.

   Note (v2.0 freeze): the 221 scored fill/hard mixes regenerate
   byte-identically with `python3 scripts/render_corpus.py --verify`
   (133/133 verified; R3 withdrawn). The 40 spine calibration fixtures
   (s01-s10 x r1-r4) are intentionally frozen artifacts: 20 reproduce
   byte-identically today (all r2), the rest predate final DSP-chain
   constants and master re-stamping, so their recipes certify the
   committed clip bytes but do not re-render. They are non-scored
   calibration inputs only; refreshing them is a v2.1 decision because
   the r3 fixtures cannot regenerate at all (talker pool withdrawn).
5. Stateful tasks ship `initial_state` in task.json; the cart on screen
   at clip start is part of the frozen input.
