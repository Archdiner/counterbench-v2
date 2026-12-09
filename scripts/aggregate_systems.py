"""Per-system aggregation from committed rows_v2.json + summary_v2.json.
Shared by README tables, HF export and web export. No external calls."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def load_all():
    rows = json.load(open(ROOT / "results" / "rows_v2.json"))
    summary = json.load(open(ROOT / "results" / "summary_v2.json"))
    return rows, summary

def pct(x, d=1):
    return round(x * 100, d)

def per_system(rows, summary):
    out = {}
    by_sys = {}
    for r in rows:
        by_sys.setdefault(r["system_id"], []).append(r)
    for sid, rs in sorted(by_sys.items()):
        hard = [r for r in rs if r["task_id"].startswith("h")]
        fill = [r for r in rs if r["task_id"].startswith("f")]
        def mean(xs):
            xs = [x for x in xs if x is not None]
            return sum(xs) / len(xs) if xs else None
        def q(vals, p):
            vals = sorted(v for v in vals if v is not None)
            if not vals:
                return None
            i = min(len(vals) - 1, int(p * len(vals)))
            return vals[i]
        lat = [r["latency_ms"] for r in rs]
        cost = sum(r.get("cost_usd") or 0 for r in rs)
        s = summary["systems"].get(sid, {})
        out[sid] = {
            "n_runs": len(rs),
            "hard": s.get("hard", {}),
            "fill": s.get("fill", {}),
            "events": s.get("events", {}),
            "item_f1": mean([r["item_f1"] for r in rs]),
            "mod_f1": mean([r["mod_f1"] for r in rs]),
            "tap": mean([r["tap_distance"] for r in rs]),
            "latency_p50_ms": q(lat, 0.5),
            "latency_p95_ms": q(lat, 0.95),
            "cost_per_sweep_usd": round(cost, 2),
            "parse_errors_total": s.get("parse_errors_total", sum(r.get("parse_errors") or 0 for r in rs)),
        }
    return out

if __name__ == "__main__":
    rows, summary = load_all()
    agg = per_system(rows, summary)
    print(json.dumps(agg, indent=1)[:2000])
