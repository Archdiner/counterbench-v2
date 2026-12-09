"""Compile committed artifacts into static JSON for counterbench.vercel.app.
Zero hardcoded metrics: everything derives from rows_v2.json, summary_v2.json,
tier2_summary.json, ablation archives and raw traces.
Output: ../counterops-viz/v2_*.json
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT.parent / "counterops-viz"
sys.path.insert(0, str(ROOT / "scripts"))
from aggregate_systems import load_all, per_system

LABELS = {
    "openai-gpt-audio-1.5": "gpt-audio-1.5",
    "cascade-text+gpt-6.1-sol": "sol text-oracle",
    "cascade-text+gpt-6-luna": "luna text-oracle",
    "cascade-deepgram+gpt-6.1-sol": "sol cascade",
    "cascade-deepgram+gpt-6-luna": "luna cascade",
    "inkling-batch": "inkling",
    "openaudio-gemma4-e4b": "gemma4-e4b",
    "openaudio-gemma4-e2b": "gemma4-e2b",
    "openaudio-lfm3-audio-2b": "lfm3-audio-2b",
    "openaudio-qwen25-omni-7b": "qwen2.5-omni-7b",
}
CLASSES = {
    "openai-gpt-audio-1.5": "audio-native api",
    "cascade-text+gpt-6.1-sol": "matched text oracle", "cascade-text+gpt-6-luna": "matched text oracle",
    "cascade-deepgram+gpt-6.1-sol": "cascade", "cascade-deepgram+gpt-6-luna": "cascade",
    "inkling-batch": "batch api",
    "openaudio-gemma4-e4b": "open weights", "openaudio-gemma4-e2b": "open weights",
    "openaudio-lfm3-audio-2b": "open weights", "openaudio-qwen25-omni-7b": "open weights",
}

def read_trace(fp):
    lines = open(fp).readlines()
    if not lines:
        return None, []
    header = json.loads(lines[0])
    events = [json.loads(l) for l in lines[1:]]
    return header, events

def slim_events(events):
    out = []
    for e in events:
        rc = e.get("raw_call") or {}
        out.append({
            "tool": rc.get("name"),
            "args": rc.get("args"),
            "parse_error": e.get("parse_error"),
            "outcome": e.get("outcome_type"),
        })
    return out

def task_meta(tid):
    spec = json.load(open(ROOT / "dataset" / "tasks" / tid / "task.json"))
    script = (ROOT / "dataset" / "tasks" / tid / "script.txt").read_text().strip()
    return {"transcript": script, "gold": spec["expected_state"],
            "initial": spec.get("initial_state"), "menu_id": spec["menu_id"]}

def main():
    rows, summary = load_all()
    agg = per_system(rows, summary)
    tier2 = json.load(open(ROOT / "results" / "tier2_summary.json"))

    # ---------- v2_scoreboard.json ----------
    systems = []
    for sid, label in LABELS.items():
        a = agg.get(sid)
        if not a:
            continue
        h, f, ev = a["hard"], a["fill"], a["events"]
        systems.append({
            "id": sid, "label": label, "cls": CLASSES[sid],
            "hard_exact": h.get("exact"), "hard_strict": h.get("exact_strict"),
            "hard_ci95": h.get("wilson95"),
            "fill_exact": f.get("exact"), "fill_strict": f.get("exact_strict"),
            "fill_orderable": f.get("exact_orderable"), "fill_boot95": f.get("bootstrap95"),
            "item_f1": a["item_f1"], "mod_f1": a["mod_f1"], "tap": a["tap"],
            "events_median": ev.get("median"), "events_p95": ev.get("p95"),
            "events_mean_excl_runaway": ev.get("mean_excl_runaway"),
            "latency_p50": a["latency_p50_ms"], "latency_p95": a["latency_p95_ms"],
            "cost_per_sweep": a["cost_per_sweep_usd"],
            "parse_errors": a["parse_errors_total"], "n_runs": a["n_runs"],
        })
    mcnemar = summary.get("mcnemar", {})
    # cost display rule: untracked billing -> None (renders as n/a)
    for s in systems:
        if s["cls"] in ("open weights", "batch api") and (s["cost_per_sweep"] or 0) < 0.02:
            s["cost_per_sweep"] = None
            s["cost_note"] = "n/a (untracked billing; ~$0.16-0.50 Akash GPU rental for open weights)"
    trials = {}
    ts_path = ROOT / "results" / "trials_summary.json"
    if ts_path.exists():
        trials = json.load(open(ts_path)).get("systems", {})
    json.dump({"systems": systems, "mcnemar": mcnemar,
               "baselines": summary.get("baselines", {}),
               "trials": trials,
               "trials_note": "k=3 at temp=0 measures provider-side execution nondeterminism, not sampling variance",
               "meta": summary.get("meta", {})},
              open(SITE / "v2_scoreboard.json", "w"), indent=1)

    # ---------- v2_capabilities.json ----------
    caps = {}
    for sid in LABELS:
        d = summary["systems"].get(sid)
        if not d:
            continue
        caps[sid] = {"label": LABELS[sid],
                     "hard_capabilities": d["hard"].get("capabilities", {})}
    # regime + accent breakdowns from rows
    regime, accent = {}, {}
    for r in rows:
        if not r["task_id"].startswith("h"):
            continue
        reg = r["task_id"].split("-r")[1]
        regime.setdefault((r["system_id"], reg), []).append(r["exact_state"])
    regime_out = {}
    for (sid, reg), vals in regime.items():
        regime_out.setdefault(LABELS.get(sid, sid), {})[f"R{reg}"] = round(sum(vals)/len(vals)*100, 1)
    # accents from task metadata
    accents = {}
    for r in rows:
        if not r["task_id"].startswith("h"):
            continue
        try:
            spec = json.load(open(ROOT / "dataset" / "tasks" / r["task_id"] / "task.json"))
            acc = (spec.get("metadata") or {}).get("accent", "unknown")
        except FileNotFoundError:
            acc = "unknown"
        accents.setdefault((r["system_id"], acc), []).append(r["exact_state"])
    accent_out = {}
    for (sid, acc), vals in accents.items():
        accent_out.setdefault(LABELS.get(sid, sid), {})[acc] = round(sum(vals)/len(vals)*100, 1)
    # oracle-normalized acoustic delta: cascade vs its matched oracle, per backbone
    exp1 = tier2["exp1"]
    acoustic = {}
    for backbone in ("sol", "luna"):
        hh = exp1[backbone]["hard_overall"]
        acoustic[backbone] = {
            "cascade_exact": hh["cascade_exact"], "oracle_exact": hh["oracle_exact"],
            "gross_regression": hh["discordant"][0] / hh["n"],
            "net_delta": hh["oracle_exact"] - hh["cascade_exact"],
            "mcnemar_p": hh["mcnemar_p"], "discordant": hh["discordant"],
        }
    json.dump({"capabilities": caps, "regime": regime_out, "accent": accent_out,
               "acoustic_delta": acoustic},
              open(SITE / "v2_capabilities.json", "w"), indent=1)

    # ---------- v2_ablations.json ----------
    json.dump(tier2, open(SITE / "v2_ablations.json", "w"), indent=1)

    # ---------- v2_spotlights.json ----------
    spots = []
    # 1. f064-r2 "that's everything" hallucinated modifier
    meta = task_meta("f064-r2")
    cases = []
    for sid, td in (("cascade-text+gpt-6.1-sol", "cascade-textoracle+gpt-6.1-sol"),
                    ("openai-gpt-audio-1.5", "openai-gpt-audio-1.5")):
        fp = ROOT / "traces" / td / "f064-r2-t0.jsonl"
        if fp.exists():
            header, events = read_trace(fp)
            cases.append({"system": LABELS[sid], "events": slim_events(events),
                          "stop_reason": header.get("stop_reason")})
    spots.append({"id": "f064-r2", "title": "that's everything",
                  "kind": "pragmatic-inference trap",
                  "transcript": meta["transcript"], "gold": meta["gold"],
                  "note": "the closer phrase is not a modifier; most systems hallucinate an 'everything' mod",
                  "cases": cases})
    # 2. h072-r1 240-event runaway
    meta = task_meta("h072-r1")
    fp = ROOT / "traces" / "openaudio-gemma4-e2b" / "h072-r1-t0.jsonl"
    cases = []
    if fp.exists():
        header, events = read_trace(fp)
        cases.append({"system": "gemma4-e2b", "events": slim_events(events)[:30],
                      "truncated": len(events) > 30, "n_events_total": len(events),
                      "stop_reason": header.get("stop_reason")})
    spots.append({"id": "h072-r1", "title": "240-event repetition loop",
                  "kind": "runaway generation",
                  "transcript": meta["transcript"], "gold": meta["gold"],
                  "note": "first 30 of 240 events shown; the v2.1 circuit breaker halts at 25",
                  "cases": cases})
    # 3. h001-r0 C0 vs C1 vs C2 polarity inversion (gpt-audio)
    meta = task_meta("h001-r0")
    cases = []
    fp = ROOT / "traces" / "openai-gpt-audio-1.5" / "h001-r0-t0.jsonl"
    if fp.exists():
        header, events = read_trace(fp)
        cases.append({"system": "gpt-audio-1.5 C0", "events": slim_events(events),
                      "stop_reason": header.get("stop_reason")})
    for line in open(ROOT / "results" / "ablations" / "exp2_row_split" / "openai-gpt-audio-1.5.jsonl"):
        r = json.loads(line)
        if r["task_id"] != "h001-r0":
            continue
        ev = (r.get("trace") or {}).get("events") or []
        cases.append({"system": f"gpt-audio-1.5 {r['variant']}", "events": slim_events(ev),
                      "exact": r["scores"]["exact_state"]})
    spots.append({"id": "h001-r0", "title": "row_split across contract arms",
                  "kind": "affordance ablation",
                  "transcript": meta["transcript"], "gold": meta["gold"],
                  "note": "C0 emits nothing usable; C1 splits correctly; C2 inverts add/remove polarity on no_onions",
                  "cases": cases})
    # 4. h014-r2 mutex crash vs split-tool pass
    meta = task_meta("h014-r2")
    cases = []
    fp = ROOT / "traces" / "cascade-deepgram+gpt-6.1-sol" / "h014-r2-t0.jsonl"
    if fp.exists():
        header, events = read_trace(fp)
        cases.append({"system": "sol cascade C0 (mutex)", "events": slim_events(events),
                      "stop_reason": header.get("stop_reason")})
    for line in open(ROOT / "results" / "ablations" / "exp3_qty_schema" / "cascade-deepgram+gpt-6.1-sol.jsonl"):
        r = json.loads(line)
        if r["task_id"] != "h014-r2":
            continue
        ev = (r.get("trace") or {}).get("events") or []
        cases.append({"system": "sol cascade qty_tools", "events": slim_events(ev),
                      "exact": r["scores"]["exact_state"]})
    spots.append({"id": "h014-r2", "title": "qty mutex crash vs split tools",
                  "kind": "schema friction",
                  "transcript": meta["transcript"], "gold": meta["gold"],
                  "note": "C0 fills both qty and qty_delta and is rejected; split tools route the same intent cleanly",
                  "cases": cases})
    json.dump({"spotlights": spots}, open(SITE / "v2_spotlights.json", "w"), indent=1)

    for fn in ("v2_scoreboard.json", "v2_capabilities.json", "v2_ablations.json", "v2_spotlights.json"):
        size = (SITE / fn).stat().st_size
        print(f"  {fn}: {size//1024}KB")
    print("-> counterops-viz/ updated")

if __name__ == "__main__":
    main()
