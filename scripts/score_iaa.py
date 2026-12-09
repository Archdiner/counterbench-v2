"""Inter-annotator agreement scorer. Compares a completed blind annotation
file against committed v2.0 gold. Offline, deterministic.

Outputs: exact cart agreement rate, action-type Cohen's kappa
(mutate vs clarification vs unavailable), item/mod F1 agreement,
and a markdown disagreement table.

Usage: python3 scripts/score_iaa.py data/iaa/blind_packet_36.completed.json
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def canon(lines):
    """Canonical multiset of cart lines for comparison."""
    from collections import Counter
    out = Counter()
    for l in lines or []:
        key = (l.get("sku_id"), int(l.get("qty", 1)),
               tuple(sorted(l.get("mods") or [])))
        out[key] += 1
    return out


def action_type(state, initial, flags):
    if flags and any(str(f).startswith("clarification:") for f in flags):
        return "clarification"
    if flags and any(str(f).startswith("unavailable:") for f in flags):
        return "unavailable"
    return "mutate" if canon(state) != canon(initial) else "mutate"


def kappa(pairs):
    """Cohen's kappa over (gold_label, ann_label) pairs."""
    labels = sorted({l for p in pairs for l in p})
    n = len(pairs)
    if n == 0:
        return None
    agree = sum(1 for g, a in pairs if g == a) / n
    pe = 0.0
    for l in labels:
        pg = sum(1 for g, _ in pairs if g == l) / n
        pa = sum(1 for _, a in pairs if a == l) / n
        pe += pg * pa
    if pe >= 1.0:
        return 1.0
    return round((agree - pe) / (1 - pe), 4)


def expand_units(lines):
    """Expand cart lines into individual units: (sku, mods) x qty."""
    from collections import Counter
    out = Counter()
    for l in lines or []:
        out[(l.get("sku_id"), tuple(sorted(l.get("mods") or [])))] += int(l.get("qty", 1))
    return out


def f1_scores(ref_lines, hyp_lines):
    """Unit-level item F1 and mod F1 between two carts."""
    ref, hyp = expand_units(ref_lines), expand_units(hyp_lines)
    # multiset overlap on (sku,qty,mods) units scaled by qty
    tp = sum(min(ref.get(k, 0), hyp.get(k, 0)) for k in set(ref) | set(hyp))
    rn, hn = sum(ref.values()), sum(hyp.values())
    if rn == 0 and hn == 0:
        item_f1 = None
    elif rn == 0 or hn == 0:
        item_f1 = 0.0
    else:
        p, r = tp / hn, tp / rn
        item_f1 = 2 * p * r / (p + r) if (p + r) else 0.0
    # mod f1: compare (sku, mod) pairs across unit-expanded carts
    ref_mods, hyp_mods = set(), set()
    for k in ref:
        for m in k[1]:
            ref_mods.add((k[0], m))
    for k in hyp:
        for m in k[1]:
            hyp_mods.add((k[0], m))
    mod_tps = len(ref_mods & hyp_mods)
    if not ref_mods and not hyp_mods:
        mod_f1 = None
    elif not ref_mods or not hyp_mods:
        mod_f1 = 0.0
    else:
        p = mod_tps / len(hyp_mods)
        r = mod_tps / len(ref_mods)
        mod_f1 = 2 * p * r / (p + r) if (p + r) else 0.0
    return item_f1, mod_f1


def score_packet(completed_path):
    data = json.load(open(completed_path))
    tasks = data["tasks"] if "tasks" in data else data
    rows_out = []
    pairs = []
    cart_agree = 0
    item_f1s, mod_f1s = [], []
    for t in tasks:
        tid = t["task_id"]
        gold_spec = json.load(open(ROOT / "dataset" / "tasks" / tid / "task.json"))
        gold_state = gold_spec["expected_state"]
        gold_flags = gold_spec.get("expected_flags") or []
        ann_state = t.get("annotated_state")
        ann_flags = t.get("annotated_flags") or []
        if ann_state is None:
            rows_out.append({"task_id": tid, "status": "unannotated"})
            continue
        initial = gold_spec.get("initial_state") or []
        exact = int(canon(ann_state) == canon(gold_state) and
                    sorted(map(str, ann_flags)) == sorted(map(str, gold_flags)))
        cart_agree += exact
        g_act = action_type(gold_state, initial, gold_flags)
        a_act = action_type(ann_state, initial, ann_flags)
        pairs.append((g_act, a_act))
        i_f1, m_f1 = f1_scores(gold_state, ann_state)
        if i_f1 is not None:
            item_f1s.append(i_f1)
        if m_f1 is not None:
            mod_f1s.append(m_f1)
        rows_out.append({"task_id": tid, "exact": exact,
                         "gold_action": g_act, "ann_action": a_act,
                         "item_f1": i_f1, "mod_f1": m_f1,
                         "gold_state": gold_state, "ann_state": ann_state,
                         "gold_flags": gold_flags, "ann_flags": ann_flags})
    scored = [r for r in rows_out if "exact" in r]
    n = len(scored)
    result = {
        "n_tasks": len(tasks), "n_scored": n,
        "exact_cart_agreement": round(cart_agree / n, 4) if n else None,
        "action_type_kappa": kappa(pairs),
        "mean_item_f1": round(sum(item_f1s) / len(item_f1s), 4) if item_f1s else None,
        "mean_mod_f1": round(sum(mod_f1s) / len(mod_f1s), 4) if mod_f1s else None,
    }
    md = ["# IAA disagreement table", "",
          f"exact cart agreement: {result['exact_cart_agreement']} | "
          f"action kappa: {result['action_type_kappa']} | "
          f"itemF1 {result['mean_item_f1']} | modF1 {result['mean_mod_f1']}", "",
          "| task | gold action | ann action | exact | gold | annotation |", "|---|---|---|---|---|---|"]
    for r in scored:
        if not r["exact"]:
            md.append(f"| {r['task_id']} | {r['gold_action']} | {r['ann_action']} | 0 | "
                      f"`{json.dumps(r['gold_state'])}` `{json.dumps(r['gold_flags'])}` | "
                      f"`{json.dumps(r['ann_state'])}` `{json.dumps(r['ann_flags'])}` |")
    if all(r["exact"] for r in scored):
        md.append("| (none) | - | - | - | perfect agreement | - |")
    result["disagreement_md"] = "\n".join(md)
    return result


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "data/iaa/blind_packet_36.completed.json"
    res = score_packet(path)
    print(json.dumps({k: v for k, v in res.items() if k != "disagreement_md"}, indent=1))
    out = Path(path).with_suffix(".iaa_report.md")
    out.write_text(res["disagreement_md"])
    print(f"-> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
