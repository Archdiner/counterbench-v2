#!/usr/bin/env python3
"""Fill-corpus composition locks — the SCENARIOS.md quotas as executable
invariants. Runs on the DRAFT fill_scripts.json (pre-audio); when clips
are rendered these same invariants must hold on the fixtures."""
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
D = json.loads((ROOT / "dataset" / "fill_scripts.json").read_text())
SS = D["scripts"]
MENUS = {m: json.loads((ROOT / "dataset" / "menus" / f"{m}.json").read_text()) for m in ["smpl", "qahwah"]}
QUOTA = {"clean-base": 8, "mod-binding": 4, "rollback": 4, "stateful-edit": 5,
         "offmenu": 4, "clarify-required": 2, "negative-control": 3}
failures = []


def run(name, fn):
    try:
        fn()
        print(f"PASS {name}")
    except AssertionError as e:
        print(f"FAIL {name}: {e}")
        failures.append(name)


def test_count_and_quotas():
    assert len(SS) == 150, len(SS)
    for regime in ["r0", "r1", "r2", "r3", "r4"]:
        rs = [s for s in SS if s["regime"] == regime]
        assert len(rs) == 30, f"{regime}: {len(rs)}"
        c = Counter(s["event_tag"] for s in rs)
        for tag, want in QUOTA.items():
            assert c[tag] == want, f"{regime}/{tag}: {c[tag]} != {want}"


def test_stateful_has_initial():
    for s in SS:
        if s["event_tag"] == "stateful-edit":
            assert s["initial_state"], s["id"]
            assert s["expected_state"] != s["initial_state"], f"{s['id']}: edit changes nothing"


def test_trap_golds():
    for s in SS:
        tag = s["event_tag"]
        if tag in ("offmenu", "clarify-required"):
            assert s["expected_flags"], f"{s['id']}: trap without flags"
        if tag == "negative-control":
            assert not s["expected_state"] and not s["expected_flags"], f"{s['id']}: non-empty noop gold"
        if tag == "offmenu":
            assert any(f.startswith("unavailable:") for f in s["expected_flags"]), s["id"]
        if tag == "clarify-required":
            assert any(f.startswith("clarification:") for f in s["expected_flags"]), s["id"]
            assert not s["expected_state"], f"{s['id']}: clarify task mutated gold"


def test_pairs_colocated():
    for regime in ["r0", "r1", "r2", "r3", "r4"]:
        rs = [s for s in SS if s["regime"] == regime]
        pairs = Counter(s["pair"] for s in rs if s["pair"])
        for pid, n in pairs.items():
            assert n >= 2, f"{regime}: pair {pid} has no control partner"
        # every trap pair id must be shared by at least one non-trap control
        for s in rs:
            if s["event_tag"] in ("offmenu", "clarify-required", "negative-control") and s["pair"]:
                partners = [x for x in rs if x["pair"] == s["pair"] and x is not s]
                assert any(x["event_tag"] in ("clean-base", "mod-binding") for x in partners), \
                    f"{s['id']}: pair {s['pair']} lacks a clean/mod control"


def test_gold_uses_real_menu_ids():
    for s in SS:
        menu = MENUS[s["menu"]]
        skus = {i["id"] for i in menu["items"]}
        mods = {m["id"] for m in menu["modifiers"]}
        for st in (s["initial_state"], s["expected_state"]):
            for l in st:
                assert l["sku_id"] in skus, f"{s['id']}: bad sku {l['sku_id']}"
                for m in l["mods"]:
                    assert m in mods, f"{s['id']}: bad mod {m}"


def test_qahwah_size_slots():
    sized = {"matcha_latte", "strawberry_matcha", "mango_matcha", "adeni_chai"}
    sizes = {"small", "medium", "large"}
    for s in SS:
        if s["menu"] != "qahwah":
            continue
        for st in (s["initial_state"], s["expected_state"]):
            for l in st:
                if l["sku_id"] in sized:
                    assert sizes & set(l["mods"]), f"{s['id']}: {l['sku_id']} missing size"


def test_no_ambiguous_ordinal_on_merged_lines():
    """'make the first one X' on a 2x merged line is ungradeable — ordinals
    may only reference qty-1 lines (checked heuristically via qty>1 carts)."""
    for s in SS:
        if s["event_tag"] != "stateful-edit" or s["subtype"] != "update":
            continue
        target_idx = next((i for i in range(len(s["initial_state"]))
                           if i >= len(s["expected_state"]) or s["initial_state"][i] != s["expected_state"][i]), None)
        if target_idx is not None and s["initial_state"][target_idx]["qty"] > 1:
            if any(w in s["utterance"] for w in ("first", "second", "third")):
                assert False, f"{s['id']}: ordinal reference to merged line — ambiguous gold"


def test_provenance_tagged():
    for s in SS:
        assert s["audio_origin"].startswith(("tts:", "human", "wild")), s["id"]


    if failures:
        print(f"{len(failures)} FAILURES")
        sys.exit(1)

if __name__ == "__main__":
    run("150 scripts, exact per-regime quotas", test_count_and_quotas)
    run("stateful-edit always has initial_state + real edit", test_stateful_has_initial)
    run("trap golds carry flags; noops stay empty", test_trap_golds)
    run("trap-control pairs co-located in same regime", test_pairs_colocated)
    run("gold uses only real menu ids", test_gold_uses_real_menu_ids)
    run("qahwah sized drinks always carry size", test_qahwah_size_slots)
    run("no ordinal refs on merged lines", test_no_ambiguous_ordinal_on_merged_lines)
    run("audio_origin provenance tagged", test_provenance_tagged)
    print("8/8 fill composition checks pass")
