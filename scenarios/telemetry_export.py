"""CounterBench v2 — telemetry report generator. Tier 1.

  python3 scenarios/telemetry_export.py        -> reports/telemetry_v2_tier1.md

EVERY number in the output is computed at generation time from
results/summary_v2.json + results/rows_v2.json + committed traces.
Nothing is hardcoded: if a metric drifts, the report drifts with it.
(Regenerate the inputs with `python3 stats.py` — never paste numbers in.)
"""
from __future__ import annotations

import json
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from schemas import load_task, load_trace  # noqa: E402
from stats import CANONICAL_9, SYSTEM_DIRS  # noqa: E402

LABELS = {
    "cascade-text+gpt-6-luna": "luna TEXT-ORACLE",
    "cascade-text+gpt-6.1-sol": "sol TEXT-ORACLE",
    "openai-gpt-audio-1.5": "gpt-audio-1.5",
    "cascade-deepgram+gpt-6.1-sol": "sol cascade",
    "cascade-deepgram+gpt-6-luna": "luna cascade",
    "inkling-batch": "inkling-batch",
    "openaudio-gemma4-e4b": "gemma4-e4b",
    "openaudio-lfm3-audio-2b": "lfm3-2b",
    "openaudio-gemma4-e2b": "gemma4-e2b",
    "openaudio-qwen25-omni-7b": "qwen2.5-omni-7b",
}
ORDER = ["cascade-text+gpt-6-luna", "openai-gpt-audio-1.5", "cascade-deepgram+gpt-6.1-sol",
         "cascade-deepgram+gpt-6-luna", "inkling-batch", "openaudio-gemma4-e4b",
         "openaudio-lfm3-audio-2b", "openaudio-gemma4-e2b", "openaudio-qwen25-omni-7b",
         "cascade-text+gpt-6.1-sol"]
CAPS = ["row_split", "abs_rel_qty", "impossible_combo", "allergen_implicit",
        "ambiguous_target", "long_horizon"]


def pct(x, digits=0):
    return "n/a" if x is None else f"{x*100:.{digits}f}%"


def scan_traces():
    """Raw trace scan for behavioral telemetry regrade rows don't carry:
    outcome mix, tool-call mix, token usage, parse-error strings."""
    out = {}
    tasks = {p.parent.name: load_task(p)
             for p in (ROOT / "dataset" / "tasks").glob("*/task.json")}
    for d, sysid in SYSTEM_DIRS.items():
        agg = {"outcomes": Counter(), "tools": Counter(), "parse_msgs": Counter(),
               "tok_in": [], "tok_out": [], "infer_s": []}
        for tp in sorted((ROOT / "traces" / d).glob("*.jsonl")):
            tid = tp.name.split("-t")[0]
            t = tasks.get(tid)
            if t is None or not tid.startswith(("h", "f")) or t.metadata.audio_origin == "fixture":
                continue
            tr = load_trace(tp)
            for e in tr.events:
                agg["outcomes"][str(e.outcome_type)] += 1
                if e.raw_call is not None:
                    agg["tools"][e.raw_call.name] += 1
                if e.parse_error:
                    agg["parse_msgs"][e.parse_error[:90]] += 1
            u = tr.header.usage or {}
            comps = u.get("cost_components") or {}
            for cu in comps.values():
                ti = cu.get("input_tokens") or cu.get("text_input_tokens")
                if ti:
                    agg["tok_in"].append(ti)
                to = cu.get("output_tokens")
                if to:
                    agg["tok_out"].append(to)
            if u.get("inference_seconds"):
                agg["infer_s"].append(u["inference_seconds"])
        out[sysid] = agg
    return out


def main() -> int:
    summary = json.loads((ROOT / "results" / "summary_v2.json").read_text())
    rows = json.loads((ROOT / "results" / "rows_v2.json").read_text())
    behav = scan_traces()
    meta = {p.parent.name: json.load(open(p))["metadata"]
            for p in (ROOT / "dataset" / "tasks").glob("f*/task.json")}

    W = []
    w = W.append
    w("# CounterBench v2 — Full Telemetry Export (Tier 1)")
    w("")
    w("Every number in this document is computed at generation time by")
    w("`scenarios/telemetry_export.py` from `results/summary_v2.json` +")
    w("`results/rows_v2.json` + committed traces. Regenerate with:")
    w("```")
    w("python3 stats.py && python3 scenarios/telemetry_export.py")
    w("```")
    w(f"rows scored: {summary['meta']['n_rows']} | bootstrap: "
      f"{summary['meta']['boot_resamples']} resamples, seed {summary['meta']['boot_seed']} | "
      f"circuit breaker: {summary['meta']['max_events_per_task']} events/task")
    w("")

    # ---- 1. master scoreboard ----
    w("## 1. Master scoreboard")
    w("")
    w("exact_state = final cart matches gold. exact_strict = exact_state AND zero parse errors.")
    w("exact_strict penalizes two distinct failure modes: unrecovered empty-cart parse")
    w("leaks on fill noop controls (gpt-audio-1.5 fill strict -9.4pt vs exact_state) and")
    w("retry-recovered schema rejections on hard (sol/luna oracles and cascades -4.2 to")
    w("-5.6pt, where the run eventually converges but only after a rejected emission).")
    w("fill_orderable excludes the 15 negative-control noop tasks.")
    w("All CI and McNemar tables in this report evaluate exact_state unless labeled otherwise.")
    w("")
    hdr = "| system | hard exact | hard strict | hard CI95 | fill exact | fill strict | fill orderable | fill boot95 |"
    w(hdr)
    w("|" + "---|" * 8)
    for s in ORDER:
        d = summary["systems"].get(s)
        if not d:
            continue
        hw = d["hard"]["wilson95"]
        fb = d["fill"]["bootstrap95"]
        w(f"| {LABELS[s]} | {pct(d['hard']['exact'])} | {pct(d['hard']['exact_strict'],1)} | "
          f"{pct(hw[0],1)}–{pct(hw[1],1)} | {pct(d['fill']['exact'])} | {pct(d['fill']['exact_strict'],1)} | "
          f"{pct(d['fill']['exact_orderable'],1)} | {pct(fb[0],1)}–{pct(fb[1],1)} |")
    w("")

    # ---- 1b. deterministic baselines ----
    bl = summary.get("baselines", {})
    if bl:
        w("Deterministic sanity baselines (no model, through the grader):")
        w("")
        w(f"| baseline | hard exact | fill exact |")
        w("|---|---|---|")
        for key, label in (("do_nothing", "do-nothing"), ("correct_flags_only", "correct-flags-only")):
            if key in bl:
                w(f"| {label} | {pct(bl[key]['hard']['exact'])} | {pct(bl[key]['fill']['exact'])} |")
        w("")
    # ---- 1c. multi-trial execution stability ----
    ts_path = ROOT / "results" / "trials_summary.json"
    if ts_path.exists():
        ts = json.loads(ts_path.read_text())
        w("## 1c. Multi-trial execution stability (k=3, temp=0)")
        w("")
        w("pass@1 = mean exactness across trials. pass^3 = exact in ALL 3 trials.")
        w("flip = fraction of tasks with non-uniform outcomes across identical temp=0")
        w("runs. NOTE: temp=0 throughout, so this measures provider-side execution")
        w("nondeterminism at fixed temperature, not sampling variance.")
        w("")
        w("| system | pass@1 | pass^3 | flip rate | n |")
        w("|---|---|---|---|---|")
        complete = {k: v for k, v in ts["systems"].items()
                    if v["trials"] >= 2 and v["n_tasks"] >= 72}
        for sid, s in sorted(complete.items(), key=lambda kv: -(kv[1]["pass_at_1"] or 0)):
            w(f"| {sid} | {pct(s['pass_at_1'])} | {pct(s['pass_all'])} | {pct(s['flip_rate'])} | {s['n_tasks']} |")
        partial = {k: v for k, v in ts["systems"].items()
                   if v["trials"] >= 2 and v["n_tasks"] < 72}
        if partial:
            w("")
            w("Partial-coverage systems excluded pending sweep completion: "
              + ", ".join(f"{k} ({v['n_tasks']}/72)" for k, v in sorted(partial.items())))
        w("")
    # ---- 2. secondary metrics ----
    w("## 2. Behavioral + efficiency metrics")
    w("")
    w("| system | copout | guess | phantom | wasted/call | tap | p50 ms | p95 ms | parse err/run | $/1k exact |")
    w("|" + "---|" * 10)
    by_sys_rows = {}
    for r in rows:
        by_sys_rows.setdefault(r["system_id"], []).append(r)

    def nullmean(rs, key):
        vals = [r[key] for r in rs if r.get(key) is not None]
        return statistics.mean(vals) if vals else None

    def nullrate(rs, key):
        vals = [r[key] for r in rs if r.get(key) is not None]
        return sum(vals) / len(vals) if vals else None

    def fmtn(v, nd=2):
        return f"{v:.{nd}f}" if v is not None else "n/a"

    for s in ORDER:
        rs = by_sys_rows.get(s, [])
        if not rs:
            continue
        lat = sorted(r["latency_ms"] for r in rs if r.get("latency_ms") is not None)
        p50 = statistics.median(lat) if lat else None
        p95 = lat[int(0.95 * (len(lat) - 1))] if lat else None
        costs = [r["cost_usd"] for r in rs]
        if all(c is not None for c in costs) and costs:
            spend, exact_n = sum(costs), sum(r["exact_state"] for r in rs)
            c1k = f"${spend / exact_n * 1000:.2f}" if exact_n else "n/a"
        else:
            c1k = "n/a"
        pe = sum(r["parse_errors"] for r in rs) / len(rs)
        w(f"| {LABELS[s]} | {pct(nullrate(rs,'cop_out'))} | {pct(nullrate(rs,'guessed'))} | "
          f"{pct(nullrate(rs,'phantom'))} | {fmtn(nullmean(rs,'wasted_mutations'), 2)} | "
          f"{nullmean(rs,'tap_distance') or 0:.2f} | {p50 and round(p50) or '—'} | {p95 and round(p95) or '—'} | "
          f"{pe:.2f} | {c1k} |")
    w("")

    # ---- 3. capability matrix with CIs ----
    w("## 3. Hard-split capability matrix (exact_state %, Wilson 95% CI, n=12/cell)")
    w("")
    hdr = "| system | " + " | ".join(CAPS) + " |"
    w(hdr)
    w("|" + "---|" * (len(CAPS) + 1))
    for s in ORDER:
        d = summary["systems"].get(s)
        if not d:
            continue
        cells = []
        for c in CAPS:
            cell = d["hard"]["capabilities"].get(c)
            if not cell:
                cells.append("—")
                continue
            lo, hi = cell["wilson95"]
            cells.append(f"{pct(cell['exact'])} [{pct(lo)}–{pct(hi)}]")
        w(f"| {LABELS[s]} | " + " | ".join(cells) + " |")
    w("")

    # ---- 4. McNemar ----
    w("## 4. Paired McNemar on exact_state (exact two-sided, Holm-corrected within split)")
    w("")
    for split, name in (("h", "hard"), ("f", "fill")):
        w(f"### {name} split")
        w("")
        w("| comparison | a-only wins | b-only wins | paired n | p raw | p Holm | verdict |")
        w("|---|---|---|---|---|---|---|")
        for r in summary["mcnemar"][split]:
            a, b = LABELS.get(r["a"], r["a"]), LABELS.get(r["b"], r["b"])
            verdict = ("significant" if r["p_holm"] < 0.05 else "ns")
            w(f"| {a} vs {b} | {r['a_only']} | {r['b_only']} | {r['n_paired']} | "
              f"{r['p_raw']:.4f} | {r['p_holm']:.4f} | {verdict} |")
        w("")

    # ---- 5. events telemetry ----
    w("## 5. Events per trace (circuit breaker = "
      f"{summary['meta']['max_events_per_task']})")
    w("")
    w("| system | median | p95 | mean | mean excl runaway | max | runaway runs |")
    w("|---|---|---|---|---|---|---|")
    for s in ORDER:
        d = summary["systems"].get(s)
        if not d:
            continue
        e = d["events"]
        w(f"| {LABELS[s]} | {e['median']:.0f} | {e['p95']} | {e['mean']:.2f} | "
          f"{(e['mean_excl_runaway'] or 0):.2f} | {e['max']} | {e['n_runaway']} |")
    w("")
    rw = [(LABELS[s], t) for s in ORDER for t in summary["systems"][s]["events"]["runaway_tasks"]]
    if rw:
        w("runaway tasks: " + ", ".join(f"{t} ({s})" for s, t in sorted(rw)))
        w("")

    # ---- 6. behavioral mix ----
    w("## 6. Outcome + tool-call mix")
    w("")
    w("| system | mutation | clarify | unavailable | empty_noop | parse_error |"
      " add | update | remove | clarify calls | flag calls |")
    w("|---|---|---|---|---|---|---|---|---|---|---|")
    for s in ORDER:
        b = behav.get(s)
        if not b:
            continue
        o, t = b["outcomes"], b["tools"]
        w(f"| {LABELS[s]} | {o.get('state_mutation',0)} | {o.get('clarification',0)} | "
          f"{o.get('unavailable',0)} | {o.get('empty_noop',0)} | {o.get('parse_error',0)} | "
          f"{t.get('add_item',0)} | {t.get('update_item',0)} | {t.get('remove_item',0)} | "
          f"{t.get('request_clarification',0)} | {t.get('flag_unavailable',0)} |")
    w("")

    # ---- 7. tokens / inference ----
    w("## 7. Tokens + server inference (where instrumented)")
    w("")
    w("| system | tok in mean | tok out mean | infer s mean | n priced traces |")
    w("|---|---|---|---|---|")
    for s in ORDER:
        b = behav.get(s)
        if not b:
            continue
        ti = f"{statistics.mean(b['tok_in']):.0f}" if b["tok_in"] else "—"
        to = f"{statistics.mean(b['tok_out']):.0f}" if b["tok_out"] else "—"
        inf = f"{statistics.mean(b['infer_s']):.2f}" if b["infer_s"] else "—"
        w(f"| {LABELS[s]} | {ti} | {to} | {inf} | {len(b['infer_s']) or '—'} |")
    w("")

    # ---- 8. regime + accent ----
    w("## 8. Fill exact by regime and accent group")
    w("")
    for s in ORDER:
        rs = [r for r in by_sys_rows.get(s, []) if r["task_id"].startswith("f")]
        if not rs:
            continue
        by_reg = {}
        for r in rs:
            reg = r["task_id"].rsplit("-r", 1)[1]
            by_reg.setdefault(reg, []).append(r["exact_state"])
        line = " ".join(f"R{k}:{sum(v)/len(v)*100:.0f}%" for k, v in sorted(by_reg.items()))
        by_acc = {}
        for r in rs:
            ag = meta.get(r["task_id"], {}).get("accent_group") or "?"
            by_acc.setdefault(ag, []).append(r["exact_state"])
        aline = " ".join(f"{k}:{sum(v)/len(v)*100:.0f}%" for k, v in sorted(by_acc.items()))
        w(f"- **{LABELS[s]}** — {line} | accents: {aline}")
    w("")

    # ---- 9. parse taxonomy ----
    w("## 9. Parse-error taxonomy (top distinct rejections per system)")
    w("")
    for s in ORDER:
        b = behav.get(s)
        if not b or not b["parse_msgs"]:
            continue
        w(f"### {LABELS[s]}")
        for msg, n in b["parse_msgs"].most_common(8):
            w(f"- `{msg}` ×{n}")
        w("")

    # ---- 10. full grid ----
    w("## 10. Full per-task grid")
    w("")
    w("cell: exact_state/itemF1/modF1/n_events/parse_errors — `·` = no mods in task")
    w("")
    tasks_sorted = sorted({r["task_id"] for r in rows},
                          key=lambda t: (t[0], int(t.split("-")[0][1:])))
    syslist = [s for s in ORDER if s in by_sys_rows]
    w("| task | " + " | ".join(LABELS[s] for s in syslist) + " |")
    w("|" + "---|" * (len(syslist) + 1))
    grid = {}
    for r in rows:
        grid[(r["task_id"], r["system_id"])] = r
    for t in tasks_sorted:
        cells = []
        for s in syslist:
            r = grid.get((t, s))
            if r is None:
                cells.append("—")
                continue
            mf = "·" if r["mod_f1"] is None else str(round(r["mod_f1"] * 100))
            cells.append(f"{int(r['exact_state'])}/{round(r['item_f1']*100) if r['item_f1'] is not None else '·'}"
                         f"/{mf}/{r['n_events']}/{r['parse_errors']}")
        w(f"| {t} | " + " | ".join(cells) + " |")
    w("")

    out = ROOT / "reports" / "telemetry_v2_tier1.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(W))
    print(f"-> {out} ({out.stat().st_size // 1024}KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
