"""CounterBench v2 — hard-capability harness tests (v2.1).
Run: python3 tests/test_hard_edge_cases.py

Covers: row-splitting, abs/rel qty edits, incompatible-modifier rejection,
allergen/implicit-constraint metadata + enums, ambiguous-target enum,
capability validation/slicing, and a 35s long-horizon clip through
degrade.py + validate.py invariants."""
import json
import math
import struct
import sys
import tempfile
import wave
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cart import Cart, ToolError, normalize_slots
from schemas import CartLine, load_menu, TaskFixture
from grader import flags_match, exact_match, normalize
from validate import check_task

QA = load_menu(ROOT / "dataset" / "menus" / "qahwah.json")
SMPL = load_menu(ROOT / "dataset" / "menus" / "smpl.json")

results = []
def run(name, fn):
    try:
        fn()
        results.append((name, True, ""))
    except Exception as e:
        results.append((name, False, f"{type(e).__name__}: {e}"))

# ---------------- row splitting ----------------

def test_row_split_composition():
    """qty2 line customized per-unit: update qty->1 + add new modded row."""
    c = Cart()
    c.add_item(SMPL, "double_smash", 2, [])
    assert len(c.lines) == 1 and c.lines[0].qty == 2
    c.update_item(SMPL, 0, qty=1)
    c.add_item(SMPL, "double_smash", 1, ["no_onions"])
    assert len(c.lines) == 2, f"expected 2 rows, got {len(c.lines)}"
    rows = {(l.sku_id, l.qty, tuple(l.mods)) for l in c.lines}
    assert ("double_smash", 1, ()) in rows
    assert ("double_smash", 1, ("no_onions",)) in rows

def test_row_split_grading_distinguishes():
    """normalize() must treat split rows as different from qty2 uniform —
    the capability is only measurable if exact_match can tell them apart."""
    split = [CartLine(sku_id="double_smash", qty=1, mods=[]),
             CartLine(sku_id="double_smash", qty=1, mods=["no_onions"])]
    uniform = [CartLine(sku_id="double_smash", qty=2, mods=["no_onions"])]
    assert normalize(split, SMPL) != normalize(uniform, SMPL)

def test_row_split_no_unintended_merge():
    """distinct-mod rows must NOT merge even after later adds of either."""
    c = Cart()
    c.add_item(SMPL, "double_smash", 1, [])
    c.add_item(SMPL, "double_smash", 1, ["no_onions"])
    c.add_item(SMPL, "double_smash", 1, ["no_onions"])  # merges onto row 2 only
    assert len(c.lines) == 2
    assert c.lines[1].qty == 2 and c.lines[0].qty == 1

# ---------------- abs vs rel qty ----------------

def test_abs_qty():
    c = Cart([CartLine(sku_id="fries", qty=1, mods=[])])
    c.update_item(SMPL, 0, qty=3)          # "make it 3" — absolute
    assert c.lines[0].qty == 3

def test_rel_qty_plus():
    c = Cart([CartLine(sku_id="fries", qty=1, mods=[])])
    c.update_item(SMPL, 0, qty_delta=2)    # "add 2 more" — relative
    assert c.lines[0].qty == 3

def test_rel_qty_minus():
    c = Cart([CartLine(sku_id="fries", qty=3, mods=[])])
    c.update_item(SMPL, 0, qty_delta=-1)   # "drop one"
    assert c.lines[0].qty == 2

def test_qty_both_error():
    c = Cart([CartLine(sku_id="fries", qty=1, mods=[])])
    try:
        c.update_item(SMPL, 0, qty=2, qty_delta=2)
    except ToolError as e:
        assert "mutually exclusive" in str(e)
        return
    raise AssertionError("qty+qty_delta both accepted")

def test_qty_delta_below_one():
    c = Cart([CartLine(sku_id="fries", qty=1, mods=[])])
    try:
        c.update_item(SMPL, 0, qty_delta=-1)
    except ToolError as e:
        assert "remove_item" in str(e)
        return
    raise AssertionError("qty_delta to 0 accepted")

def test_qty_delta_nonzero_int():
    c = Cart([CartLine(sku_id="fries", qty=2, mods=[])])
    for bad in (1.5, "2"):
        try:
            c.update_item(SMPL, 0, qty_delta=bad)
        except ToolError:
            continue
        raise AssertionError(f"qty_delta={bad!r} accepted")

def test_qty_delta_zero_is_absent():
    """zero-delta tolerance: structured-output models fill the whole schema
    with zero-defaults — qty_delta:0 alongside qty is a no-op, not a conflict.
    Regression test for the h001 harness audit (every row-split rejected)."""
    c = Cart([CartLine(sku_id="double_smash", qty=2, mods=[])])
    c.update_item(SMPL, 0, qty=1, qty_delta=0, add_mods=[], remove_mods=[])
    assert c.lines[0].qty == 1
    c2 = Cart([CartLine(sku_id="fries", qty=2, mods=[])])
    c2.update_item(SMPL, 0, qty_delta=0)   # lone zero delta: harmless no-op
    assert c2.lines[0].qty == 2

# ---------------- incompatible modifiers ----------------

def test_incompatible_add_hot_extra_ice():
    try:
        Cart().add_item(QA, "matcha_latte", 1, ["hot", "extra_ice"])
    except ToolError as e:
        assert "incompatible modifiers" in str(e)
        return
    raise AssertionError("hot+extra_ice accepted")

def test_incompatible_dual_milk():
    try:
        Cart().add_item(QA, "matcha_latte", 1, ["oat", "almond"])
    except ToolError as e:
        assert "incompatible" in str(e)
        return
    raise AssertionError("dual milk accepted")

def test_incompatible_dual_size():
    try:
        Cart().add_item(QA, "matcha_latte", 1, ["small", "large"])
    except ToolError:
        return
    raise AssertionError("dual size accepted")

def test_incompatible_update_path():
    c = Cart()
    c.add_item(QA, "matcha_latte", 1, ["medium", "iced"])
    try:
        c.update_item(QA, 0, add_mods=["hot"])   # hot vs iced already on line
    except ToolError:
        return
    raise AssertionError("update to hot+iced accepted")

def test_legal_combos_pass():
    c = Cart()
    c.add_item(QA, "matcha_latte", 1, ["medium", "oat", "less_ice", "iced"])
    c.add_item(QA, "adeni_chai", 1, ["hot", "large"])
    assert len(c.lines) == 2

def test_conflict_helper():
    assert QA.incompatible_conflict(["hot", "extra_ice"]) is not None
    assert QA.incompatible_conflict(["oat", "whole"]) is not None
    assert QA.incompatible_conflict(["medium", "oat", "iced"]) is None
    assert QA.incompatible_conflict([]) is None

# ---------------- allergen / implicit constraints ----------------

def test_menu_metadata_present():
    ml = QA.item("matcha_latte")
    assert "dairy" in ml.allergens
    assert any("milk" in d for d in ml.defaults)
    ds = SMPL.item("double_smash")
    assert "gluten" in ds.allergens and "dairy" in ds.allergens
    assert "bun" in ds.defaults

def test_allergen_enum_accepted():
    slots = normalize_slots("allergen_conflict")
    assert slots == ["allergen_conflict"]
    assert normalize_slots("incompatible_modifier") == ["incompatible_modifier"]
    assert normalize_slots("ambiguous_target") == ["ambiguous_target"]

def test_allergen_flag_grades():
    """gold clarification:allergen_conflict matches the emitted flag."""
    assert flags_match(["clarification:allergen_conflict"], ["clarification:allergen_conflict"])
    assert not flags_match(["clarification:allergen_conflict"], ["clarification:milk"])
    assert not flags_match([], ["clarification:allergen_conflict"])

def test_ambiguous_target_flag_grades():
    assert flags_match(["clarification:ambiguous_target"], ["clarification:ambiguous_target"])
    assert not flags_match(["clarification:item"], ["clarification:ambiguous_target"])

# ---------------- capability tagging / validation ----------------

def _write_task(d, caps, compound):
    d = pathlib.Path(d)
    d.mkdir(parents=True, exist_ok=True)
    rate, speech, tail = 16000, 1200, 1000
    n_s, n_t = rate * speech // 1000, rate * tail // 1000
    samples = [int(10000 * math.sin(2 * math.pi * 220 * i / rate)) for i in range(n_s)] + [0] * n_t
    with wave.open(str(d / "clip.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    task = {
        "task_id": d.name, "audio_path": "clip.wav", "menu_id": "qahwah",
        "initial_state": [], "expected_state": [], "expected_flags": [],
        "metadata": {"acoustic_category": "clean", "speech_end_ms": speech,
                     "event_tags": ["clean-base"], "audio_origin": "tts:test",
                     "capabilities": caps, "compound": compound},
    }
    (d / "task.json").write_text(json.dumps(task))
    return d

def test_capability_isolated_ok():
    with tempfile.TemporaryDirectory() as td:
        d = _write_task(td + "/x-r0", ["row_split"], False)
        assert check_task(d, {"qahwah": QA}) == []

def test_capability_multi_isolated_rejected():
    with tempfile.TemporaryDirectory() as td:
        d = _write_task(td + "/x-r0", ["row_split", "abs_rel_qty"], False)
        errs = check_task(d, {"qahwah": QA})
        assert any("compound=false" in e for e in errs), errs

def test_capability_compound_ok():
    with tempfile.TemporaryDirectory() as td:
        d = _write_task(td + "/x-r0", ["row_split", "abs_rel_qty"], True)
        assert check_task(d, {"qahwah": QA}) == []

def test_capability_unknown_rejected():
    with tempfile.TemporaryDirectory() as td:
        d = _write_task(td + "/x-r0", ["mind_reading"], False)
        errs = check_task(d, {"qahwah": QA})
        assert any("not in" in e for e in errs), errs

# ---------------- long-horizon degrade ----------------

import pytest as _pytest
_DEMAND_BED = pathlib.Path(__file__).resolve().parent.parent / "dataset" / "noise_beds" / "demand_pcafeter.wav"

@_pytest.mark.skipif(not _DEMAND_BED.exists(),
                     reason="external DEMAND bed absent; fetch with python3 scenarios/pull_beds.py")
def test_long_horizon_35s():
    """35s master -> degrade render r2 -> validate invariants on output."""
    import numpy as np
    from degrade import render
    with tempfile.TemporaryDirectory() as td:
        master = pathlib.Path(td) / "masters" / "lh01"
        master.mkdir(parents=True)
        rate = 16000
        speech_ms, tail_ms = 34000, 1000
        n = rate * (speech_ms + tail_ms) // 1000
        rng = np.random.default_rng(7)
        samples = np.zeros(n)
        end = rate * speech_ms // 1000
        samples[:end] = rng.standard_normal(end) * 8000  # dense speech-ish energy
        xi = np.clip(samples, -32768, 32767).astype(np.int16)
        with wave.open(str(master / "clip.wav"), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
            w.writeframes(xi.tobytes())
        task = {
            "task_id": "lh01-r0", "audio_path": "clip.wav", "menu_id": "qahwah",
            "initial_state": [], "expected_state": [], "expected_flags": [],
            "metadata": {"acoustic_category": "clean", "speech_end_ms": speech_ms,
                         "event_tags": ["clean-base"], "audio_origin": "tts:test",
                         "capabilities": ["long_horizon"], "compound": False},
        }
        (master / "task.json").write_text(json.dumps(task))
        out_root = pathlib.Path(td) / "tasks"
        recipe = render(master, "r2", out_root, seed=0)
        out = out_root / "lh01-r2"
        assert (out / "clip.wav").exists()
        errs = check_task(out, {"qahwah": QA})
        assert errs == [], errs
        # bed looped across the whole 35s — no silent stretch in the noise floor
        import wave as wv
        with wv.open(str(out / "clip.wav"), "rb") as w:
            frames = w.readframes(w.getnframes())
        audio = np.frombuffer(frames, dtype=np.int16).astype(np.float64)
        tail_zone = audio[int(34.5 * rate):int(35.0 * rate)]
        assert np.sqrt(np.mean(tail_zone ** 2)) > 100, "noise bed died before clip end"
        dur_s = len(audio) / rate
        assert 34.9 < dur_s < 35.1, dur_s

# ---------------- run ----------------

if __name__ == "__main__":
    for nm, fn in sorted(((k, v) for k, v in list(globals().items()) if k.startswith("test_")), key=lambda kv: kv[0]):
        run(nm, fn)

    fails = [r for r in results if not r[1]]
    for nm, ok, err in results:
        print(("PASS " if ok else "FAIL ") + nm + (f": {err}" if err else ""))
    print(f"{len(results) - len(fails)}/{len(results)} hard-edge-case checks pass")
    sys.exit(1 if fails else 0)
