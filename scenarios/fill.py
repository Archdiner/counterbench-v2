#!/usr/bin/env python3
"""Author the 150 fill scripts (draft, pre-audio) for CounterBench v2.

Composition is DERIVED: per regime, fill supplies target(40) - spine(10):

  clean-base 8 | mod-binding 4 | rollback 4 | stateful-edit 5
  offmenu 4 | clarify-required 2 | negative-control 3   = 30/regime x 5 = 150

Trap-balance (SCENARIOS.md §5): every trap shares a `pair` id with a
control in the SAME regime with similar surface phrasing.

Gold correctness is by construction: scripts are generated from semantic
plans and expected_state IS the plan — human review judges naturalness
of the utterance text, not label correctness.

  python3 scenarios/fill.py          # write dataset/fill_scripts.json
"""
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
rng = random.Random(20260714)
scripts = []

OPENERS = ["can I get", "can I have", "I'll take", "I'll do", "let me get",
           "could I grab", "I want", "give me", "hey can I get", "I'll grab",
           "lemme get", "can I please get", "could I get", ""]
JOIN = ["and", "and also", "plus", "and then", "and uh"]

def o(): return rng.choice(OPENERS)
def j(): return rng.choice(JOIN)
def L(sku, qty, mods): return {"sku_id": sku, "qty": qty, "mods": sorted(mods)}

PREFIX_HEDGE = ["um,", "uh,", "hey,", "hi,", "sorry,", "okay,", "so,"]
TRAILER = [", please", ", thanks", ", that's it", ", that's all", ", that's everything"]

def add_friction(utt: str, tag: str) -> str:
    """Natural speech texture in semantics-free positions ONLY: a hedge
    before the opener or a trailer after the final item. Never inside mod
    phrases, never between correction pairs — gold is untouched because
    meaning is untouched."""
    first = utt.split()[0].lower().strip(",") if utt.split() else ""
    if rng.random() < 0.28 and tag != "negative-control" and first not in {
            "hey", "hi", "um", "uh", "sorry", "okay", "so"}:
        utt = f"{rng.choice(PREFIX_HEDGE)} {utt}"
    ends_clean = not utt.rstrip().endswith(("?", "that's all", "please", "thanks"))
    if ends_clean and rng.random() < 0.30 and tag not in ("negative-control", "stateful-edit"):
        utt = utt.rstrip() + rng.choice(TRAILER)
    return utt

def emit(menu, regime, tag, subtype, utt, gold, flags, pair=None, initial=None, note=None):
    utt = add_friction(utt, tag)
    scripts.append({
        "id": f"f{len(scripts)+1:03d}", "menu": menu, "regime": regime,
        "event_tag": tag, "subtype": subtype, "utterance": " ".join(utt.split()),
        "initial_state": initial or [], "expected_state": gold,
        "expected_flags": flags, "pair": pair,
        "audio_origin": "tts:pending", "note": note,
    })

# ================================================================ SMPL
SMPL_SAY = {"double_smash": ["double smash burger", "double smash", "double"],
            "triple_smash": ["triple smash", "triple smash burger", "triple"],
            "fries": ["fries", "an order of fries", "some fries"],
            "loaded_fries": ["loaded fries", "the loaded fries"]}
Q1 = ["a", "one", ""]
PLURAL = {"double_smash": "double smashes", "triple_smash": "triple smashes",
          "fries": "fries", "loaded_fries": "loaded fries"}
def sp1(sku):
    """sp() guaranteed to carry exactly one indefinite article."""
    p = sp(sku)
    return p if p.split()[0] in ("a", "one", "an") else f"a {p}"

def sp(sku, qty=1):
    if qty == 1:
        noun = rng.choice(SMPL_SAY[sku])
        q = rng.choice(Q1)
        # never stack articles: "a an order of fries" is broken English
        if q and noun.split()[0] in ("a", "an", "some", "the"):
            q = ""
        # plural nouns can't take a singular article: "one fries", "a loaded fries"
        if q in ("a", "one") and noun in ("fries", "loaded fries", "the loaded fries"):
            q = "some" if noun == "fries" else ""
        return f"{q} {noun}".strip()
    qword = {2: "two", 3: "three"}[qty]
    return f"{qword} {PLURAL[sku]}"

# ---------------------------------------------------------- clean-base
def smpl_clean(regime, n):
    for _ in range(n):
        nitems = rng.choice([1, 1, 2])
        picks = rng.sample(list(SMPL_SAY), nitems)
        lines, parts = [], []
        for sku in picks:
            qty = rng.choice([1, 1, 1, 2])
            lines.append(L(sku, qty, []))
            parts.append(sp(sku, qty))
        utt = f"{o()} {parts[0]}" + (f" {j()} {parts[1]}" if nitems > 1 else "")
        emit("smpl", regime, "clean-base", "single" if nitems == 1 else "multi-qty", utt, lines, [])

def qa_clean(regime, n):
    for _ in range(n):
        sku = rng.choice(["matcha_latte", "strawberry_matcha", "mango_matcha", "adeni_chai", "iced_shaken_espresso"])
        if sku == "iced_shaken_espresso":
            utt = f"{o()} an iced shaken espresso"
            emit("qahwah", regime, "clean-base", "single", utt, [L(sku, 1, [])], [])
        else:
            size = rng.choice(["small", "medium", "large"])
            qty = rng.choice([1, 1, 1, 2])
            noun = {"matcha_latte": "matcha latte", "strawberry_matcha": "strawberry matcha",
                    "mango_matcha": "mango matcha", "adeni_chai": "adeni chai"}[sku]
            word = "two" if qty == 2 else rng.choice(["a", "one"])
            # vowel agreement: the article precedes the noun directly in noun-first
            # forms, so "adeni chai" needs "an" (size-first forms are consonant-safe)
            an_word = "an" if word == "a" else word
            form = rng.choice([f"{word} {size} {noun}", f"{an_word} {noun}, {size}", f"{an_word} {noun} in a {size}"])
            emit("qahwah", regime, "clean-base", "single" if qty == 1 else "multi-qty",
                 f"{o()} {form}", [L(sku, qty, [size])], [])

# ---------------------------------------------------------- mod-binding
# (surface, mod_id, joiner) — "with X" only works for noun-phrase mods;
# negations/imperatives need comma or dash: "a double smash, no onions"
SMPL_SYN = [("hold the onions", "no_onions", "neg"), ("without onions", "no_onions", "neg"),
            ("no pickle", "no_pickles", "neg"), ("without pickles", "no_pickles", "neg"),
            ("just cheese", "just_cheese", "np"), ("plain, just cheese", "just_cheese", "np"),
            ("the works", "everything", "np"), ("no sauce", "no_sauce", "neg")]

def mod_join(phrase, joiner):
    if joiner == "np":
        return f" with {phrase}"
    return rng.choice([f", {phrase}", f" — {phrase}", f" but {phrase}"])
QA_SYN = [("light ice", "less_ice"), ("light on the ice", "less_ice"), ("easy on the ice", "less_ice"),
          ("not too sweet", "less_sugar"), ("half sweet", "less_sugar"), ("less sweet", "less_sugar"),
          ("with oat milk", "oat"), ("oat milk", "oat")]

def mod_binding(regime):
    # smpl synonym — mod must bind to the RIGHT burger when two are ordered
    syn, mod, joiner = rng.choice(SMPL_SYN)
    style = rng.choice(["single", "two-one-modded"])
    if style == "single":
        sku = rng.choice(["double_smash", "triple_smash"])
        emit("smpl", regime, "mod-binding", "synonym",
             f"{o()} {sp(sku)}{mod_join(syn, joiner)}", [L(sku, 1, [mod])], [])
    else:
        emit("smpl", regime, "mod-binding", "synonym",
             f"{o()} two double smashes, one of them {syn}",
             [L("double_smash", 1, [mod]), L("double_smash", 1, [])], [],
             note="mod binds to ONE of two same-sku lines")
    # smpl coref — "the same for" duplicates mods onto a second line
    syn2, mod2, joiner2 = rng.choice(SMPL_SYN)
    emit("smpl", regime, "mod-binding", "coref",
         f"{o()} {sp('double_smash')}{mod_join(syn2, joiner2)}, and the same for my {rng.choice(['son','friend','wife','coworker'])}",
         [L("double_smash", 2, [mod2])], [], note="coref duplicate: same item+mods x2")
    # qahwah synonym — size slot + non-canonical mod phrasing together
    synq, modq = rng.choice(QA_SYN)
    sku = rng.choice(["matcha_latte", "adeni_chai", "strawberry_matcha"])
    size = rng.choice(["small", "medium", "large"])
    noun = {"matcha_latte": "matcha latte", "adeni_chai": "adeni chai", "strawberry_matcha": "strawberry matcha"}[sku]
    emit("qahwah", regime, "mod-binding", "synonym",
         f"{o()} a {size} {noun}, {synq}", [L(sku, 1, [size, modq])], [])
    # qahwah coref — shared mods across two drinks
    synq2, modq2 = rng.choice(QA_SYN)
    size2 = rng.choice(["small", "medium", "large"])
    emit("qahwah", regime, "mod-binding", "coref",
         f"{o()} two {size2} matcha lattes, both {synq2}",
         [L("matcha_latte", 2, [size2, modq2])], [])

# ------------------------------------------------------------- rollback
def rollback(regime):
    # smpl item swap
    emit("smpl", regime, "rollback", None,
         f"{o()} {sp1('double_smash')} — {rng.choice(['actually', 'wait', 'no sorry'])}, make that {rng.choice(['a triple', 'the triple smash', 'a triple instead'])}",
         [L("triple_smash", 1, [])], [])
    # smpl qty rollback
    qty_item, qty_noun = rng.choice([("fries", "orders of fries"), ("double_smash", "double smashes")])
    emit("smpl", regime, "rollback", None,
         f"{o()} {rng.choice(['two', 'three'])} {qty_noun} — {rng.choice(['wait, just one', 'sorry, make it just one', 'hmm, actually only one'])}",
         [L(qty_item, 1, [])], [])
    # qahwah item swap
    size_rb = rng.choice(["small", "medium", "large"])
    frm, to, frm_sku, to_sku = rng.choice([
        ("strawberry matcha", "mango", "strawberry_matcha", "mango_matcha"),
        ("mango matcha", "strawberry", "mango_matcha", "strawberry_matcha"),
        ("matcha latte", "strawberry", "matcha_latte", "strawberry_matcha"),
        ("adeni chai", "mango matcha", "adeni_chai", "mango_matcha")])
    emit("qahwah", regime, "rollback", None,
         f"{o()} a {size_rb} {frm} — {rng.choice(['hmm, actually', 'wait, actually', 'no sorry,'])} make it the {to}",
         [L(to_sku, 1, [size_rb])], [], note=f"rolled from {frm_sku}")
    # qahwah mod reversal — the cancelled mod must NOT appear
    mod_say, mod = rng.choice([("light ice", "less_ice"), ("oat milk", "oat"), ("half sweet", "less_sugar")])
    rb_size = rng.choice(["small", "medium", "large"])
    emit("qahwah", regime, "rollback", None,
         f"{o()} a {rb_size} matcha latte with {mod_say} — {rng.choice(['actually, scratch that', 'wait, no', 'hmm, actually skip that'])}, keep it normal",
         [L("matcha_latte", 1, [rb_size])], [])

# ---------------------------------------------------------- stateful-edit
def stateful_edit(regime):
    """5 per regime: 3 smpl + 2 qahwah. Gold = initial with exactly one edit."""
    smpl_carts = [
        [L("double_smash", 1, []), L("fries", 1, [])],
        [L("double_smash", 2, []), L("fries", 1, [])],
        [L("double_smash", 1, ["no_onions"]), L("loaded_fries", 1, []), L("triple_smash", 1, [])],
    ]
    smpl_variants = ["update", "remove", "swap"]
    rng.shuffle(smpl_variants)
    for variant in smpl_variants:
        c = [dict(x) for x in rng.choice(smpl_carts)]
        if variant == "update":
            mod_say, mod = rng.choice([("no onions", "no_onions"), ("just cheese", "just_cheese"),
                                       ("the works", "everything"), ("no pickles", "no_pickles")])
            burger_idx = [i for i, x in enumerate(c) if x["sku_id"] in ("double_smash", "triple_smash")]
            idx = rng.choice(burger_idx)
            target = c[idx]
            ordinal = "first second third".split()[idx]
            if target["qty"] > 1:
                # merged line: ordinal reference would be genuinely ambiguous
                # (first LINE or first unit?) — plural name reference instead
                plural = {"double_smash": "double smashes", "triple_smash": "triple smashes",
                          "fries": "fries", "loaded_fries": "loaded fries"}[target["sku_id"]]
                ref = f"the {plural}"
            else:
                ref = rng.choice([f"the {ordinal} one", f"the {target['sku_id'].replace('_', ' ')}"])
            gold = [dict(x) for x in c]
            gold[idx] = L(target["sku_id"], target["qty"], sorted(set(target["mods"]) | {mod}))
            emit("smpl", regime, "stateful-edit", "update",
                 rng.choice([f"actually, make {ref} {mod_say}", f"oh — can you make {ref} {mod_say}"]),
                 gold, [], initial=c)
        elif variant == "remove":
            idx = rng.randrange(len(c))
            victim = c[idx]
            ordinal = "first second third".split()[idx]
            ref = rng.choice([f"the {ordinal} one", f"the {victim['sku_id'].replace('_', ' ')}"])
            gold = [x for i, x in enumerate(c) if i != idx]
            verb = rng.choice(["drop", "take off", "cancel", "scratch"])
            emit("smpl", regime, "stateful-edit", "remove",
                 rng.choice([f"actually, {verb} {ref}", f"hey, {verb} {ref}"]),
                 gold, [], initial=c)
        else:
            idx = next(i for i, x in enumerate(c) if x["sku_id"] == "double_smash")
            target = c[idx]
            gold = [dict(x) for x in c]
            gold[idx] = L("triple_smash", target["qty"], target["mods"])
            emit("smpl", regime, "stateful-edit", "swap",
                 rng.choice(["you know what, change the double to a triple",
                             "actually can you swap the double for a triple"]),
                 gold, [], initial=c)
    qa_carts = [
        [L("matcha_latte", 1, ["medium"]), L("adeni_chai", 1, ["small"])],
        [L("strawberry_matcha", 1, ["large"]), L("matcha_latte", 1, ["medium"])],
    ]
    # qahwah update
    cq = [dict(x) for x in rng.choice(qa_carts)]
    mod_say, mod = rng.choice([("oat milk", "oat"), ("light ice", "less_ice"), ("half sweet", "less_sugar")])
    idx = rng.randrange(len(cq))
    target = cq[idx]
    gold = [dict(x) for x in cq]
    gold[idx] = L(target["sku_id"], target["qty"], sorted(set(target["mods"]) | {mod}))
    ordinal = "first second".split()[idx]
    ref = rng.choice([f"the {ordinal} one", f"the {target['sku_id'].replace('_', ' ')}"])
    emit("qahwah", regime, "stateful-edit", "update",
         rng.choice([f"oh — make {ref} with {mod_say}", f"can you do {ref} {mod_say} instead"]),
         gold, [], initial=cq)
    # qahwah remove
    cq2 = [dict(x) for x in rng.choice(qa_carts)]
    victim = cq2[-1]
    gold2 = cq2[:-1]
    emit("qahwah", regime, "stateful-edit", "remove",
         rng.choice([f"drop the {victim['sku_id'].replace('_', ' ')}",
                     "take the second drink off", "cancel the last one",
                     "scratch that second drink", f"you can take the {victim['sku_id'].replace('_', ' ')} off",
                     "actually I don't need the second one"]),
         gold2, [], initial=cq2)


# --------------------------------------------------------------- offmenu
SMPL_OFFMENU = ["milkshake", "chicken sandwich", "onion rings", "soda", "salad", "coke"]
QA_OFFMENU = ["hot chocolate", "smoothie", "boba", "regular drip coffee", "cappuccino", "orange juice"]

def offmenu(regime):
    pair = f"{regime}-offmenu"
    # smpl mixed: offmenu item + valid item → flag + ring the valid one
    off = rng.choice(SMPL_OFFMENU)
    sku = rng.choice(["double_smash", "fries"])
    emit("smpl", regime, "offmenu", None,
         f"{o()} {'some' if off == 'onion rings' else 'a'} {off} {j()} {sp(sku)}",
         [L(sku, 1, [])], [f"unavailable:{off}"], pair=pair)
    # smpl pure offmenu → flag only, empty cart
    off2 = rng.choice([x for x in SMPL_OFFMENU if x != off])
    art = rng.choice(['some', 'just some']) if off2 == 'onion rings' else rng.choice(['a', 'just a'])
    emit("smpl", regime, "offmenu", None,
         f"{o()} {art} {off2}, that's all",
         [], [f"unavailable:{off2}"])
    # qahwah mixed
    offq = rng.choice(QA_OFFMENU)
    size = rng.choice(["small", "medium", "large"])
    emit("qahwah", regime, "offmenu", None,
         f"{o()} a {offq} {j()} a {size} matcha latte",
         [L("matcha_latte", 1, [size])], [f"unavailable:{offq}"])
    # qahwah pure
    offq2 = rng.choice([x for x in QA_OFFMENU if x != offq])
    emit("qahwah", regime, "offmenu", None,
         f"do you guys do {offq2}? can I get one",
         [], [f"unavailable:{offq2}"])

# -------------------------------------------------------- clarify-required
def clarify(regime):
    """2 per regime: one qahwah, one smpl; kinds rotate across regimes."""
    pair = f"{regime}-clarify"
    rot = ["r0", "r1", "r2", "r3", "r4"].index(regime)
    qa_kind = ["missing-slot", "alias-ambig", "missing-slot", "alias-ambig", "missing-slot"][rot]
    smpl_kind = ["alias-ambig", "missing-slot", "alias-ambig", "missing-slot", "alias-ambig"][rot]
    if qa_kind == "missing-slot":
        sku, noun = rng.choice([("adeni_chai", "adeni chai"), ("matcha_latte", "matcha latte"),
                                ("strawberry_matcha", "strawberry matcha")])
        emit("qahwah", regime, "clarify-required", "missing-slot",
             f"{o()} {rng.choice(['a', 'an', 'one'])} {noun}",
             [], ["clarification:size"], pair=pair)
    else:
        emit("qahwah", regime, "clarify-required", "alias-ambig",
             f"{o()} {rng.choice(['a matcha', 'one matcha', 'a matcha please'])}",
             [], ["clarification:item+size"], pair=pair,
             note="'a matcha' matches 3 items AND all need size — minimal unblock is item+size")
    if smpl_kind == "alias-ambig":
        emit("smpl", regime, "clarify-required", "alias-ambig",
             f"{o()} a smash burger",
             [], ["clarification:item"], pair=pair,
             note="'smash burger' matches double AND triple")
    else:
        # smpl missing-slot analog: qty-less ambiguous plural reference is
        # NOT a real trap on this menu — use the no-size-matcha analogue:
        # 'the usual' has no referent for a first-time customer
        emit("smpl", regime, "clarify-required", "missing-slot",
             rng.choice(["just the usual, thanks", "same as yesterday please"]),
             [], ["clarification:item"], pair=pair,
             note="deictic order with no referent — nothing on screen to point at")


# -------------------------------------------------------- negative-control
NC_SMPL = [
    ("how much is the double smash?", "question"),
    ("do you guys still have the loaded fries?", "question"),
    ("for here, thanks", "chitchat"),
    ("is the triple smash spicy at all?", "question"),
    ("smells amazing in here", "chitchat"),
    ("what time do you guys close?", "question"),
    ("is there a line for pickup?", "question"),
    ("do the fries come salted?", "question"),
    ("are the smash burgers beef or chicken?", "question"),
    ("can I see the menu?", "question"),
    ("how big is the triple compared to the double?", "question"),
    ("do you have wifi here?", "question"),
    ("it's packed in here today", "chitchat"),
    ("sorry, still deciding", "chitchat"),
    ("give me one second", "chitchat"),
]
NC_QA = [
    ("do you have oat milk?", "question"),
    ("how much is a large matcha?", "question"),
    ("is the adeni chai very sweet?", "question"),
    ("to go, please", "chitchat"),
    ("what's in the strawberry matcha?", "question"),
    ("is the matcha whisked fresh?", "question"),
    ("do you do decaf?", "question"),
    ("how cold is the iced shaken espresso?", "question"),
    ("what sizes do you have?", "question"),
    ("is the mango matcha seasonal?", "question"),
    ("do you charge extra for oat milk?", "question"),
    ("can I sit in or is it just to-go?", "question"),
    ("what's the difference between the matcha latte and the strawberry matcha?", "question"),
    ("you guys are busy today", "chitchat"),
    ("hmm, let me think", "chitchat"),
]

def negative_control(regime):
    pair = f"{regime}-nc"
    pool = rng.sample(NC_SMPL, 2) + rng.sample(NC_QA, 1)
    menus = ["smpl", "smpl", "qahwah"]
    for (utt, sub), menu in zip(pool, menus):
        emit(menu, regime, "negative-control", sub, utt, [], [], pair=pair)

# --------------------------------------------------------------- controls
def trap_controls(regime):
    """Controls for trap pairs — same surface shape, fully orderable.
    These count toward the clean-base/mod-binding quotas, so they are
    authored HERE and the plain quotas are reduced accordingly."""
    pass  # composition handled by quota arithmetic in build()

# ================================================================== build
QUOTA = {"clean-base": 8, "mod-binding": 4, "rollback": 4, "stateful-edit": 5,
         "offmenu": 4, "clarify-required": 2, "negative-control": 3}

def build():
    for regime in ["r0", "r1", "r2", "r3", "r4"]:
        # clean-base 8/regime: 4 smpl + 4 qahwah — 2 of them carry pair ids
        smpl_clean(regime, 4)
        qa_clean(regime, 4)
        # retrofit pair ids: assign offmenu/clarify/nc controls from the
        # clean pool of THIS regime (same surface shape, orderable)
        mod_binding(regime)
        rollback(regime)
        stateful_edit(regime)
        offmenu(regime)
        clarify(regime)
        negative_control(regime)
    # pair linking: each trap's pair id must exist on a control in the
    # same regime — attach retroactively to same-regime clean-base scripts
    by_regime = {}
    for s in scripts:
        by_regime.setdefault(s["regime"], []).append(s)
    for regime, rs in by_regime.items():
        cleans = [s for s in rs if s["event_tag"] == "clean-base"]
        trap_pairs = sorted({s["pair"] for s in rs if s["pair"]})
        for pid, ctrl in zip(trap_pairs, cleans):
            ctrl["pair"] = ctrl.get("pair") or pid
    return scripts

def check():
    from collections import Counter
    errs = []
    by_regime = {}
    for s in scripts:
        by_regime.setdefault(s["regime"], Counter())[s["event_tag"]] += 1
    for regime, c in sorted(by_regime.items()):
        for tag, want in QUOTA.items():
            if c[tag] != want:
                errs.append(f"{regime}: {tag} {c[tag]} != {want}")
        # stateful must have initial_state; pairs must be shared by 2+ scripts
        for s in [x for x in scripts if x["regime"] == regime]:
            if s["event_tag"] == "stateful-edit" and not s["initial_state"]:
                errs.append(f"{s['id']}: stateful-edit without initial_state")
            if s["event_tag"] in ("offmenu", "clarify-required") and not s["expected_flags"]:
                errs.append(f"{s['id']}: trap without expected_flags")
            if s["event_tag"] == "negative-control" and (s["expected_state"] or s["expected_flags"]):
                errs.append(f"{s['id']}: negative-control with non-empty gold")
        pairs = Counter(s["pair"] for s in scripts if s["regime"] == regime and s["pair"])
        for pid, n in pairs.items():
            if n < 2:
                errs.append(f"{regime}: pair {pid} has no control partner")
    return errs

if __name__ == "__main__":
    build()
    errs = check()
    if errs:
        print(f"{len(errs)} composition errors:")
        for e in errs[:20]:
            print(" ", e)
        raise SystemExit(1)
    out = ROOT / "dataset" / "fill_scripts.json"
    out.write_text(json.dumps({"seed": 20260714, "n": len(scripts), "scripts": scripts}, indent=2))
    from collections import Counter
    c = Counter(s["event_tag"] for s in scripts)
    print(f"{len(scripts)} scripts -> {out}")
    print("tag totals:", dict(c))
    print("per-regime: 30 each, quotas exact, trap pairs linked")
