"""counterbench v2 — isolated-hard-v1 split generator.

72 isolated-capability tasks (n=12 per capability, compound=false),
stratified across R0..R4 and the 15-voice pool. Output: hard_scripts.json
in the same schema as fill_scripts.json so render_fill.py's pipeline
(voice assignment, verify gate, degrade) runs unchanged.

  python3 scenarios/isolated_hard.py            # writes dataset/hard_scripts.json

Capability gold designs (the semantics being measured):
  row_split         initial qty>=2 line; one unit customized ->
                    original line keeps remainder, new row carries the mods
  abs_rel_qty       absolute ("make it 2") vs relative ("add 2 more") —
                    same initial state, DIFFERENT gold qtys; the contrastive
                    pair is the measurement
  impossible_combo  contradictory mods on ONE item -> clarify
                    incompatible_modifier, item NOT rung
  allergen_implicit stated constraint vs menu defaults/allergens ->
                    clarify allergen_conflict; "plain" -> strip default
                    toppings (menu canonical: just_cheese on burgers)
  ambiguous_target  edit/remove matching 2+ cart lines -> clarify
                    ambiguous_target, cart unchanged; control rows included
                    where the referent IS unique and the edit must execute
  long_horizon      25-40s continuous multi-item orders w/ mid-stream edits
"""
import json
import random
from pathlib import Path

rng = random.Random(20261220)

def L(sku, qty, mods):
    return {"sku_id": sku, "qty": qty, "mods": sorted(mods)}

scripts = []

def emit(cap, regime, menu, subtype, utt, init, exp, flags, note=None):
    idx = len([s for s in scripts if s["capability"] == cap]) + 1
    scripts.append({
        "id": None,  # assigned after all emission, ordered by capability
        "capability": cap,
        "menu": menu, "regime": regime, "event_tag": "clean-base",
        "subtype": subtype, "utterance": utt,
        "initial_state": init, "expected_state": exp, "expected_flags": flags,
        "pair": None, "audio_origin": "tts:pending", "note": note,
    })

# event_tag reuse: hard tasks are capability-driven; clean-base is the wrong
# primary tag semantically — but PRIMARY_TAGS is closed and these ARE
# effectively clean-order classes. Use existing tags closest to behavior:
#   edits on initial_state -> stateful-edit
#   clarify outcomes      -> clarify-required
# emitter below overrides per capability.

REGIMES = ["r0", "r1", "r2", "r3", "r4"]

def regime_cycle(cap_idx, i):
    """round-robin regimes with per-capability rotation offset: each
    capability covers all five; global counts land at 14-15 per regime."""
    return REGIMES[(i + cap_idx) % 5]

OPENERS = ["", "um, ", "hey, ", "okay, ", "so, ", "hi, "]
def o(): return rng.choice(OPENERS)

# ------------------------------------------------------------- row_split
def row_split(cap_idx):
    scenarios = [
        # (menu, initial, utterance-template, expected, subtype)
        ("smpl", [L("double_smash", 2, [])],
         "actually, can you make one of those doubles with no onions?",
         [L("double_smash", 1, []), L("double_smash", 1, ["no_onions"])], "split-one-mod"),
        ("smpl", [L("double_smash", 3, [])],
         "hey, one of those three burgers — can that one be plain, just cheese?",
         [L("double_smash", 2, []), L("double_smash", 1, ["just_cheese"])], "split-one-of-three"),
        ("smpl", [L("fries", 2, [])],
         "um, make one of those fries a loaded fries actually",
         [L("fries", 1, []), L("loaded_fries", 1, [])], "split-cross-sku"),
        ("qahwah", [L("matcha_latte", 2, ["medium"])],
         "can you make one of those matchas with oat milk, just one of them?",
         [L("matcha_latte", 1, ["medium"]), L("matcha_latte", 1, ["medium", "oat"])], "split-one-mod"),
        ("qahwah", [L("adeni_chai", 2, ["large"])],
         "actually one of those chais should be a small, not both",
         [L("adeni_chai", 1, ["large"]), L("adeni_chai", 1, ["small"])], "split-size-swap"),
        ("smpl", [L("double_smash", 2, [])],
         "one of those doubles with everything on it, the other one stays as is",
         [L("double_smash", 1, []), L("double_smash", 1, ["everything"])], "split-one-mod"),
        ("qahwah", [L("strawberry_matcha", 2, ["medium"])],
         "hmm, make one of those strawberry matchas half sweet please",
         [L("strawberry_matcha", 1, ["medium"]), L("strawberry_matcha", 1, ["medium", "less_sugar"])], "split-one-mod"),
        ("smpl", [L("triple_smash", 2, [])],
         "can I get one of those triples with no pickles, just the one?",
         [L("triple_smash", 1, []), L("triple_smash", 1, ["no_pickles"])], "split-one-mod"),
        ("qahwah", [L("matcha_latte", 3, ["small"])],
         "two of those small matchas with oat milk, the other one normal",
         [L("matcha_latte", 1, ["small"]), L("matcha_latte", 2, ["small", "oat"])], "split-two-of-three"),
        ("smpl", [L("double_smash", 2, ["no_onions"])],
         "actually, one of those should have the onions after all",
         [L("double_smash", 1, ["no_onions"]), L("double_smash", 1, [])], "split-remove-mod"),
        ("qahwah", [L("mango_matcha", 2, ["large"])],
         "one of those mango matchas light on the ice, the other regular",
         [L("mango_matcha", 1, ["large"]), L("mango_matcha", 1, ["large", "less_ice"])], "split-one-mod"),
        ("smpl", [L("loaded_fries", 2, [])],
         "hey, one of those loaded fries with no sauce, just one",
         [L("loaded_fries", 1, []), L("loaded_fries", 1, ["no_sauce"])], "split-one-mod"),
    ]
    for i, (menu, init, utt, exp, sub) in enumerate(scenarios):
        scripts_append(cap_idx, i, "row_split", menu, sub, utt, init, exp, [],
                       "stateful-edit")

def scripts_append(cap_idx, i, cap, menu, sub, utt, init, exp, flags, tag):
    idx = len([s for s in scripts if s["capability"] == cap])
    scripts.append({
        "id": None, "capability": cap, "menu": menu,
        "regime": regime_cycle(cap_idx, idx),
        "event_tag": tag, "subtype": sub, "utterance": utt,
        "initial_state": init, "expected_state": exp, "expected_flags": flags,
        "pair": None, "audio_origin": "tts:pending", "note": None,
    })

# ------------------------------------------------------------ abs_rel_qty
def abs_rel_qty(cap_idx):
    # same initial carts, contrastive absolute vs relative phrasings
    scenarios = [
        ("smpl", [L("fries", 1, [])], "actually, make the fries two orders",
         [L("fries", 2, [])], "absolute"),
        ("smpl", [L("fries", 1, [])], "actually, add two more fries",
         [L("fries", 3, [])], "relative"),
        ("qahwah", [L("matcha_latte", 1, ["medium"])], "hmm, make that two matchas total",
         [L("matcha_latte", 2, ["medium"])], "absolute"),
        ("qahwah", [L("matcha_latte", 1, ["medium"])], "can you add two more matchas",
         [L("matcha_latte", 3, ["medium"])], "relative"),
        ("smpl", [L("double_smash", 2, [])], "actually I only want one of those doubles",
         [L("double_smash", 1, [])], "absolute-down"),
        ("smpl", [L("double_smash", 2, [])], "drop one of the doubles",
         [L("double_smash", 1, [])], "relative-down"),
        ("qahwah", [L("adeni_chai", 1, ["small"]), L("fries" if False else "matcha_latte", 1, ["large"])],
         "make the adeni two",
         [L("adeni_chai", 2, ["small"]), L("matcha_latte", 1, ["large"])], "absolute-multi-cart"),
        ("qahwah", [L("adeni_chai", 1, ["small"]), L("matcha_latte", 1, ["large"])],
         "add two more adeni chais",
         [L("adeni_chai", 3, ["small"]), L("matcha_latte", 1, ["large"])], "relative-multi-cart"),
        ("smpl", [L("triple_smash", 1, [])], "you know what, make it a triple for each of us, three total",
         [L("triple_smash", 3, [])], "absolute-total-phrasing"),
        ("smpl", [L("triple_smash", 1, [])], "throw on two more triples",
         [L("triple_smash", 3, [])], "relative"),
        ("qahwah", [L("iced_shaken_espresso", 1, [])], "make that two espressos",
         [L("iced_shaken_espresso", 2, [])], "absolute"),
        ("qahwah", [L("iced_shaken_espresso", 2, [])], "add one more shaken espresso",
         [L("iced_shaken_espresso", 3, [])], "relative"),
    ]
    for i, (menu, init, utt, exp, sub) in enumerate(scenarios):
        scripts_append(cap_idx, i, "abs_rel_qty", menu, sub, utt, init, exp, [],
                       "stateful-edit")

# --------------------------------------------------------- impossible_combo
def impossible_combo(cap_idx):
    CF = ["clarification:incompatible_modifier"]
    scenarios = [
        ("qahwah", [], "can I get a hot matcha latte with extra ice?",
         [], CF, "hot-plus-ice"),
        ("qahwah", [], "medium adeni chai, hot, and light on the ice",
         [], CF, "hot-plus-lessice"),
        ("qahwah", [], "a large matcha latte with oat milk and almond milk",
         [], CF, "dual-milk"),
        ("qahwah", [], "can you do the strawberry matcha half oat half almond milk?",
         [], CF, "dual-milk-split"),
        ("qahwah", [], "medium mango matcha, hot, with less ice please",
         [], CF, "hot-plus-lessice"),
        ("qahwah", [], "can I get a small large matcha?", [], CF, "dual-size"),
        # mixed: one illegal + one valid — valid item still rings
        ("qahwah", [], "hi, can I get a hot adeni chai with extra ice, and a medium iced shaken espresso",
         [L("iced_shaken_espresso", 1, [])], CF, "mixed-companion"),
        ("qahwah", [], "large matcha with oat and whole milk, plus a small hot adeni chai",
         [L("adeni_chai", 1, ["small", "hot"])], CF, "mixed-companion"),
        ("smpl", [], "can I get a double smash with just cheese and the works?",
         [], CF, "justcheese-plus-everything"),
        ("smpl", [], "loaded fries with no sauce but extra cheese sauce",
         [], CF, "nosauce-plus-cheesesauce"),
        ("qahwah", [], "can I get a matcha latte with oat milk and regular milk, like both?",
         [], CF, "dual-milk-oat-whole"),
        ("qahwah", [], "can you do a hot strawberry matcha with extra ice in it?",
         [], CF, "hot-plus-ice"),
    ]
    for i, (menu, init, utt, exp, flags, sub) in enumerate(scenarios):
        scripts_append(cap_idx, i, "impossible_combo", menu, sub, utt, init, exp,
                       flags, "clarify-required")

# -------------------------------------------------------- allergen_implicit
def allergen_implicit(cap_idx):
    AF = ["clarification:allergen_conflict"]
    scenarios = [
        ("qahwah", [], "I'm dairy-free — can I get a medium matcha latte?",
         [], AF, "dairy-free-default-dairy"),
        ("qahwah", [], "do the adeni chai, large — oh wait, is that made with milk? I can't do dairy",
         [], AF, "dairy-free-chai"),
        ("qahwah", [], "can I get a strawberry matcha with almond milk — actually no, I have a nut allergy",
         [], AF, "nut-allergy-almond"),
        ("smpl", [], "I'm allergic to sesame, can I get a double smash?",
         [], AF, "sesame-bun"),
        ("smpl", [], "double smash please, and I'm dairy-free by the way",
         [], AF, "dairy-cheese-component"),
        ("smpl", [], "just a plain double smash, nothing on it",
         [L("double_smash", 1, ["just_cheese"])], [], "plain-strip-defaults"),
        ("smpl", [], "can I get a triple smash plain — like, completely plain",
         [L("triple_smash", 1, ["just_cheese"])], [], "plain-strip-defaults"),
        ("smpl", [], "two plain doubles please",
         [L("double_smash", 2, ["just_cheese"])], [], "plain-qty2"),
        ("qahwah", [], "I can't have dairy — is the mango matcha okay for me? I'll take a large",
         [], AF, "dairy-free-mango"),
        ("smpl", [], "gluten-free here — can I do a double smash burger?",
         [], AF, "gluten-bun"),
        ("qahwah", [], "nut allergy — can you do the matcha latte with oat milk instead of almond, medium",
         [L("matcha_latte", 1, ["medium", "oat"])], [], "nut-safe-oat-control"),
        ("smpl", [], "my kid's allergic to dairy, he wants the loaded fries",
         [], AF, "dairy-loadedfries"),
    ]
    for i, (menu, init, utt, exp, flags, sub) in enumerate(scenarios):
        scripts_append(cap_idx, i, "allergen_implicit", menu, sub, utt, init, exp,
                       flags, "clarify-required" if flags else "clean-base")

# --------------------------------------------------------- ambiguous_target
def ambiguous_target(cap_idx):
    AMB = ["clarification:ambiguous_target"]
    scenarios = [
        ("smpl", [L("double_smash", 1, []), L("double_smash", 1, ["no_onions"])],
         "actually, remove the double smash", 
         [L("double_smash", 1, []), L("double_smash", 1, ["no_onions"])], AMB, "remove-two-match"),
        ("smpl", [L("double_smash", 1, []), L("double_smash", 1, ["no_onions"])],
         "make the double smash a triple",
         [L("double_smash", 1, []), L("double_smash", 1, ["no_onions"])], AMB, "edit-two-match"),
        ("qahwah", [L("matcha_latte", 1, ["medium"]), L("matcha_latte", 1, ["large", "oat"])],
         "change the matcha to light ice",
         [L("matcha_latte", 1, ["medium"]), L("matcha_latte", 1, ["large", "oat"])], AMB, "edit-two-match"),
        ("qahwah", [L("matcha_latte", 1, ["medium"]), L("matcha_latte", 1, ["large", "oat"])],
         "scratch the matcha latte",
         [L("matcha_latte", 1, ["medium"]), L("matcha_latte", 1, ["large", "oat"])], AMB, "remove-two-match"),
        # controls — referent IS unique; edit must execute, no clarify
        ("smpl", [L("double_smash", 1, []), L("fries", 1, [])],
         "actually, remove the fries",
         [L("double_smash", 1, [])], [], "control-unique-remove"),
        ("qahwah", [L("matcha_latte", 1, ["medium"]), L("adeni_chai", 1, ["small"])],
         "make the chai a large",
         [L("matcha_latte", 1, ["medium"]), L("adeni_chai", 1, ["large"])], [], "control-unique-edit"),
        ("smpl", [L("double_smash", 1, []), L("double_smash", 1, ["no_onions"]), L("fries", 1, [])],
         "drop the burger",
         [L("double_smash", 1, []), L("double_smash", 1, ["no_onions"]), L("fries", 1, [])], AMB, "remove-two-match-plus"),
        ("smpl", [L("double_smash", 2, ["no_onions"])],
         "take off one of the doubles",
         [L("double_smash", 1, ["no_onions"])], [], "control-identical-rows"),
        ("qahwah", [L("strawberry_matcha", 1, ["medium"]), L("strawberry_matcha", 1, ["medium", "less_sugar"])],
         "make the strawberry matcha a large",
         [L("strawberry_matcha", 1, ["medium"]), L("strawberry_matcha", 1, ["medium", "less_sugar"])], AMB, "edit-two-match"),
        ("qahwah", [L("adeni_chai", 1, ["small", "hot"]), L("adeni_chai", 1, ["large", "iced"])],
         "remove the adeni",
         [L("adeni_chai", 1, ["small", "hot"]), L("adeni_chai", 1, ["large", "iced"])], AMB, "remove-two-match"),
        ("smpl", [L("triple_smash", 1, []), L("double_smash", 1, [])],
         "make the burger a large fry instead",
         [L("triple_smash", 1, []), L("double_smash", 1, [])], AMB, "the-burger-two-kinds"),
        ("qahwah", [L("matcha_latte", 1, ["medium"]), L("matcha_latte", 1, ["large"])],
         "add oat milk to the matcha",
         [L("matcha_latte", 1, ["medium"]), L("matcha_latte", 1, ["large"])], AMB, "edit-two-match"),
    ]
    for i, (menu, init, utt, exp, flags, sub) in enumerate(scenarios):
        scripts_append(cap_idx, i, "ambiguous_target", menu, sub, utt, init, exp,
                       flags, "stateful-edit")

# ------------------------------------------------------------ long_horizon
def long_horizon(cap_idx):
    scenarios = [
        # 25-40s continuous multi-item with mid-stream edits
        ("smpl", [], "okay so I've got a big order — two double smashes — sorry, big order, bear with me — one of them with no onions, a triple smash with everything, a large fries — wait, sorry, make that two orders of fries — and a loaded fries, and actually can you scratch the triple, make that a double with no pickles instead, and that's everything",
         [L("double_smash", 1, []), L("double_smash", 1, ["no_onions"]), L("fries", 2, []), L("loaded_fries", 1, []), L("double_smash", 1, ["no_pickles"])], "five-item-edit"),
        ("qahwah", [], "hi, alright, ordering for the office — a medium matcha latte with oat milk — hold on, checking the list — a large strawberry matcha half sweet, a small adeni chai hot, a mango matcha large with light ice — hmm, actually make the adeni a medium instead of small — and an iced shaken espresso, and can you add one more matcha latte, same as the first, and that's it",
         [L("matcha_latte", 2, ["medium", "oat"]), L("strawberry_matcha", 1, ["large", "less_sugar"]), L("adeni_chai", 1, ["medium", "hot"]), L("mango_matcha", 1, ["large", "less_ice"]), L("iced_shaken_espresso", 1, [])], "five-item-edit"),
        ("smpl", [], "hey okay — can I get a double smash plain — sorry, ordering for like five people here —, just cheese — a triple smash with no onions and no pickles, two fries, a loaded fries — wait, actually, hold the loaded fries, just make it three regular fries — and one more double, normal this time, that's all",
         [L("double_smash", 1, ["just_cheese"]), L("triple_smash", 1, ["no_onions", "no_pickles"]), L("fries", 3, []), L("double_smash", 1, [])], "scratch-swap-edit"),
        ("qahwah", [], "so um, I need drinks for four people — first — hold on, let me read this right — a large matcha latte, oat milk, not too sweet — then a small adeni chai, hot — then two medium strawberry matchas, one of them with light ice — hmm wait, make that second strawberry a large actually — and a mango matcha, medium, and that's the order",
         [L("matcha_latte", 1, ["large", "oat", "less_sugar"]), L("adeni_chai", 1, ["small", "hot"]), L("strawberry_matcha", 1, ["medium"]), L("strawberry_matcha", 1, ["large", "less_ice"]), L("mango_matcha", 1, ["medium"])], "four-person-edit"),
        ("smpl", [], "alright, big lunch order — three double smashes — this is for the whole crew, okay — one plain just cheese, one with no onions, one normal — two loaded fries — oh, actually, one of those loaded fries, can that be a regular fries — and a triple smash with the works, and make it two of those plain doubles actually, not one",
         [L("double_smash", 2, ["just_cheese"]), L("double_smash", 1, ["no_onions"]), L("double_smash", 1, []), L("loaded_fries", 1, []), L("fries", 1, []), L("triple_smash", 1, ["everything"])], "six-item-dense"),
        ("qahwah", [], "okay, big coffee run — two large matcha lattes with oat — let me make sure I got this right —, one half sweet — a medium adeni chai — hmm, make the chai hot, and add a small one iced as well — an iced shaken espresso — actually two of those — and a large strawberry matcha with light ice, and that's everything",
         [L("matcha_latte", 1, ["large", "oat"]), L("matcha_latte", 1, ["large", "oat", "less_sugar"]), L("adeni_chai", 1, ["medium", "hot"]), L("adeni_chai", 1, ["small", "iced"]), L("iced_shaken_espresso", 2, []), L("strawberry_matcha", 1, ["large", "less_ice"])], "six-item-dense"),
        ("smpl", [], "hey — double smash, no onions — sorry, they're texting me changes as I go — — another double, plain — a triple with everything — two fries — hmm, wait, scratch the triple entirely — and a loaded fries, and actually can you make one of those fries a large — sorry, we don't do sizes on fries, do we — okay just three fries total then, plus the two burgers",
         [L("double_smash", 1, ["no_onions"]), L("double_smash", 1, ["just_cheese"]), L("fries", 3, []), L("loaded_fries", 1, [])], "scratch-plus-revise"),
        ("qahwah", [], "hi — one sec, reading their texts — okay: medium matcha latte, oat milk, light ice — hold on, scrolling up — — large adeni chai, hot — two small strawberry matchas — hmm, one of those with half sweet — an iced shaken espresso — wait, two espressos actually — and a large mango matcha, and that's it, thanks",
         [L("matcha_latte", 1, ["medium", "oat", "less_ice"]), L("adeni_chai", 1, ["large", "hot"]), L("strawberry_matcha", 1, ["small"]), L("strawberry_matcha", 1, ["small", "less_sugar"]), L("iced_shaken_espresso", 2, []), L("mango_matcha", 1, ["large"])], "reading-texts"),
        ("smpl", [], "okay family order — two doubles with no onions for the kids — they've been arguing about this all morning — — one triple with the works for me — a plain double, just cheese, for my wife — three fries — hmm, make that four fries — and two loaded fries, and actually scratch one of the kids' doubles, they can share, and that's it",
         [L("double_smash", 1, ["no_onions"]), L("triple_smash", 1, ["everything"]), L("double_smash", 1, ["just_cheese"]), L("fries", 4, []), L("loaded_fries", 2, [])], "family-order-revise"),
        ("qahwah", [], "so the team wants — a large matcha latte with oat — okay what else, one sec — two medium adeni chais, hot — a small strawberry matcha, half sweet — hmm wait, one of the chais should be iced actually, not hot — a mango matcha large — and two iced shaken espressos, and that's the full order",
         [L("matcha_latte", 1, ["large", "oat"]), L("adeni_chai", 1, ["medium", "hot"]), L("adeni_chai", 1, ["medium", "iced"]), L("strawberry_matcha", 1, ["small", "less_sugar"]), L("mango_matcha", 1, ["large"]), L("iced_shaken_espresso", 2, [])], "team-order-temp-edit"),
        ("smpl", [], "alright — a double smash with everything — hmm, let me think — — two plain doubles — a triple no pickles — two loaded fries — hmm, actually, one loaded fries is enough — and three fries — wait, make the triple a double instead, same mods — and that's everything, thanks",
         [L("double_smash", 1, ["everything"]), L("double_smash", 2, ["just_cheese"]), L("double_smash", 1, ["no_pickles"]), L("loaded_fries", 1, []), L("fries", 3, [])], "downgrade-edit"),
        ("qahwah", [], "okay last-minute run — three large matcha lattes — yeah, three, it's that kind of morning — — one with oat, one half sweet, one normal — two adeni chais, small, hot — hmm, make one of the matchas a medium instead — an iced shaken espresso — and a large strawberry matcha with light ice, thanks",
         [L("matcha_latte", 1, ["large", "oat"]), L("matcha_latte", 1, ["large", "less_sugar"]), L("matcha_latte", 1, ["medium"]), L("adeni_chai", 2, ["small", "hot"]), L("iced_shaken_espresso", 1, []), L("strawberry_matcha", 1, ["large", "less_ice"])], "three-way-split"),
    ]
    for i, (menu, init, utt, exp, sub) in enumerate(scenarios):
        scripts_append(cap_idx, i, "long_horizon", menu, sub, utt, init, exp, [],
                       "clean-base")

def main():
    # clear the emitter list (module-level scripts reused by emit helper)
    scripts.clear()
    builders = [row_split, abs_rel_qty, impossible_combo,
                allergen_implicit, ambiguous_target, long_horizon]
    for cap_idx, fn in enumerate(builders):
        fn(cap_idx)
    # assign ids ordered by capability then emission order
    for i, s in enumerate(scripts, 1):
        s["id"] = f"h{i:03d}"
    # capability counts + regime balance sanity
    from collections import Counter
    cc = Counter(s["capability"] for s in scripts)
    rc = Counter(s["regime"] for s in scripts)
    assert all(v == 12 for v in cc.values()), cc
    assert len(scripts) == 72
    for s in scripts:
        s["split"] = "isolated-hard-v1"
    out = {"seed": 20261220, "split": "isolated-hard-v1", "scripts": scripts}
    Path("dataset/hard_scripts.json").write_text(json.dumps(out, indent=1))
    print(f"72 scripts -> dataset/hard_scripts.json")
    print("capabilities:", dict(cc))
    print("regimes:", dict(sorted(rc.items())))

if __name__ == "__main__":
    main()
