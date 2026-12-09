"""Unit tests for scripts/score_iaa.py using synthetic annotations."""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from score_iaa import score_packet, kappa, canon, f1_scores  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PACKET = ROOT / "data" / "iaa" / "blind_packet_36.json"


def _write_completed(tmp, mutate):
    src = json.load(open(PACKET))
    for t in src["tasks"]:
        gold = json.load(open(ROOT / "dataset" / "tasks" / t["task_id"] / "task.json"))
        state = gold["expected_state"]
        flags = list(gold.get("expected_flags") or [])
        ann = {"annotated_state": mutate(state), "annotated_flags": mutate(flags) if flags else flags}
        t.update(ann)
    p = Path(tmp) / "completed.json"
    p.write_text(json.dumps(src))
    return str(p)


def test_perfect_agreement_scores_one():
    with tempfile.TemporaryDirectory() as td:
        res = score_packet(_write_completed(td, lambda x: x))
    assert res["exact_cart_agreement"] == 1.0
    assert res["action_type_kappa"] == 1.0
    assert res["mean_item_f1"] == 1.0


def test_empty_mutation_drops_agreement():
    # annotator returns empty cart everywhere: agreement must fall well below 1
    with tempfile.TemporaryDirectory() as td:
        res = score_packet(_write_completed(td, lambda x: [] if isinstance(x, list) and x and "sku_id" in (x[0] or {}) else x))
    assert res["exact_cart_agreement"] < 1.0
    assert res["n_scored"] == res["n_tasks"]


def test_kappa_perfect_and_chance():
    assert kappa([("mutate", "mutate"), ("clarification", "clarification")]) == 1.0
    k = kappa([("mutate", "clarification"), ("clarification", "mutate")])
    assert k is not None and k < 0


def test_canon_multiset_semantics():
    a = [{"sku_id": "fries", "qty": 2, "mods": []}]
    b = [{"sku_id": "fries", "qty": 1, "mods": []}, {"sku_id": "fries", "qty": 1, "mods": []}]
    assert canon(a) != canon(b)  # (qty=2 line) != two qty=1 lines in this kit
    c = [{"sku_id": "fries", "qty": 2, "mods": ["no_salt", "extra_crispy"]}]
    d = [{"sku_id": "fries", "qty": 2, "mods": ["extra_crispy", "no_salt"]}]
    assert canon(c) == canon(d)  # mod order-insensitive


def test_f1_partial_overlap():
    ref = [{"sku_id": "fries", "qty": 2, "mods": ["no_salt"]}]
    hyp = [{"sku_id": "fries", "qty": 1, "mods": ["no_salt"]}]
    i_f1, m_f1 = f1_scores(ref, hyp)
    assert i_f1 is not None and 0 < i_f1 < 1
    assert m_f1 == 1.0
