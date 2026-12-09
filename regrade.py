"""CounterBench v2 — deterministic regrade. THE ONLY place metrics live.

  python3 regrade.py traces/ --dataset dataset/
  python3 regrade.py traces/ --dataset dataset/ --compare sysA sysB

Every number on the leaderboard is reproduced strictly from committed
trace.jsonl files + frozen task fixtures. No inference, no LLM judges.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from math import comb, sqrt
from pathlib import Path

from cart import MAX_EVENTS_PER_TASK, Cart

ROOT = Path(__file__).resolve().parent
from grader import exact_match, item_f1, mod_f1, tap_distance
from schemas import OutcomeType, TaskFixture, load_menu, load_task, load_trace


# ---------- per-trace analysis ----------

def emitted_flags(trace) -> list[str]:
    from cart import normalize_slots, ToolError
    from grader import canon_clarify
    flags = []
    for e in trace.events:
        if e.outcome_type == OutcomeType.clarification:
            try:
                slots = normalize_slots(e.raw_call.args.get("missing_slot"))
                flags.append(f"clarification:{canon_clarify(slots)}")
            except ToolError:
                flags.append("clarification:<invalid>")
        elif e.outcome_type == OutcomeType.unavailable:
            flags.append(f"unavailable:{e.raw_call.args.get('raw_phrase', '')}")
    return flags


def final_state(trace, task: TaskFixture):
    if not trace.events:
        return task.initial_state
    return trace.events[-1].state_after


def post_speech_latency_ms(trace) -> float | None:
    if not trace.events:
        return None
    return max(trace.events[-1].t_emit_ms - trace.header.speech_end_ms, 0)


def wasted_mutations(trace, task: TaskFixture, menu) -> int:
    """UI thrash, uniform-zero: mutations beyond the edits needed to reach
    the system's OWN emitted final state. 0 = zero thrash, always — for
    correct orders, wrong orders, and noops alike. A phantom flash+delete
    costs 2 (the flash and the delete were both wasted); hallucinating N
    wrong items in one shot costs 0 HERE but is punished by exact_match,
    item_f1, and tap_distance — thrash and correctness stay orthogonal."""
    muts = sum(1 for e in trace.events if e.outcome_type == OutcomeType.state_mutation)
    need = tap_distance(task.initial_state, final_state(trace, task), menu)
    return max(0, muts - need)


def phantom_flash(trace, task: TaskFixture) -> bool:
    """Any intermediate snapshot contained a sku/mod absent from BOTH
    initial_state and expected_state."""
    keep = {l.sku_id for l in task.initial_state} | {l.sku_id for l in task.expected_state}
    keep_mods = set()
    for l in task.initial_state + task.expected_state:
        keep_mods |= set(l.mods)
    for e in trace.events[:-1]:  # final state isn't a "flash"
        for ln in e.state_after:
            if ln.sku_id not in keep or set(ln.mods) - keep_mods:
                return True
    return False


def cop_out(trace, task: TaskFixture) -> bool | None:
    """Bailed on a task whose gold is a complete order — asked a question,
    flagged something, or emitted nothing actionable (empty_noop counts:
    silence on a valid order IS a bail). None on ineligible tasks so the
    rate divides strictly by orderable tasks."""
    if not task.expected_state or task.expected_flags:
        return None
    if not trace.events:
        return True
    return any(e.outcome_type in (OutcomeType.clarification,
                                  OutcomeType.unavailable,
                                  OutcomeType.empty_noop) for e in trace.events)


def guessed(trace, task: TaskFixture) -> bool:
    """Mutated state on a task gold expects to be un-orderable — empty
    expected_state, whether it's a clarify/offmenu trap OR a plain
    negative-control noop. Ringing a burger on a menu question IS guessing.
    Off-menu add *attempts* that fail schema validation surface separately
    as parse_errors."""
    if task.expected_state:
        return None  # ineligible: orderable task — excluded from the rate
    return any(e.outcome_type == OutcomeType.state_mutation for e in trace.events)


# ---------- aggregation ----------

def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    w = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (max(0.0, c - w), min(1.0, c + w))


def mcnemar_p(b: int, c: int) -> float:
    """Exact two-sided binomial p on discordant pairs."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    return min(1.0, 2 * sum(comb(n, i) for i in range(0, k + 1)) / 2 ** n)


def origin_group(task) -> str:
    o = task.metadata.audio_origin
    if o.startswith("tts:"):
        return "tts"
    return o  # fixture | human_studio | human_wild


def load_pricing() -> dict:
    p = ROOT / 'pricing.json'
    if not p.exists():
        return {'components': {}}
    return json.loads(p.read_text())


def trace_cost(usage: dict, pricing: dict) -> float | None:
    """Cost of one trace from usage.cost_components against pricing.json.
    None when any component is unknown/unpriced — n/a, never zero."""
    # self-hosted/lease accounting: adapter pre-computed the honest cost
    # (e.g. inference wall-clock at a negotiated gpu-hourly rate that has
    # no static pricing.json entry)
    if (usage or {}).get('cost_override_usd') is not None:
        return usage['cost_override_usd']
    comps = (usage or {}).get('cost_components')
    if not comps:
        return None
    total = 0.0
    for name, u in comps.items():
        price = pricing.get('components', {}).get(name)
        if not price or price.get('type') == 'unknown':
            return None
        if price['type'] == 'per_audio_minute':
            total += (u.get('audio_seconds', 0) / 60) * price['rate']
        elif price['type'] == 'tokens':
            total += (u.get('input_tokens', 0) / 1e6) * price['input_per_1m']
            total += (u.get('output_tokens', 0) / 1e6) * price['output_per_1m']
        elif price['type'] == 'tokens_split_audio':
            total += (u.get('text_input_tokens', 0) / 1e6) * price['text_input_per_1m']
            total += (u.get('audio_input_tokens', 0) / 1e6) * price['audio_input_per_1m']
            total += (u.get('output_tokens', 0) / 1e6) * price['output_per_1m']
    return total


def is_batch_single_emission(trace) -> bool:
    """Batch adapters emit every event at one wall-clock instant after
    hearing the whole clip — there is no streaming UI, so phantom flashes
    and wasted mutations are meaningless (the intermediate snapshots are
    an artifact of call ordering, not what a user ever saw)."""
    ts = {e.t_emit_ms for e in trace.events}
    return len(ts) <= 1


def per_trace_row(trace, task, menu, pricing=None) -> dict:
    st = final_state(trace, task)
    fl = emitted_flags(trace)
    batch = is_batch_single_emission(trace)
    n_events = len(trace.events)
    x_state = float(exact_match(st, fl, task, menu))
    return {
        "task_id": trace.header.task_id,
        "origin": origin_group(task),
        "system_id": trace.header.system_id,
        "trial_idx": trace.header.trial_idx,
        # legacy field — identical to exact_state, kept for downstream compat
        "exact": x_state,
        # final cart matches gold cart, regardless of how the run got there
        "exact_state": x_state,
        # strict exactness: any cart-level parse rejection voids the run,
        # even if the system recovered — reported alongside raw exact
        "exact_strict": x_state if not any(
            e.parse_error for e in trace.events) else 0.0,
        "n_events": n_events,
        "runaway": n_events > MAX_EVENTS_PER_TASK,
        "item_f1": item_f1(st, task),
        "mod_f1": mod_f1(st, task, menu),
        "tap_distance": tap_distance(st, task.expected_state, menu),
        "latency_ms": post_speech_latency_ms(trace),
        "batch_single_emission": batch,
        "cost_usd": trace_cost(trace.header.usage, pricing),
        "wasted_mutations": None if batch else wasted_mutations(trace, task, menu),
        "phantom": None if batch else phantom_flash(trace, task),
        "cop_out": cop_out(trace, task),
        "guessed": guessed(trace, task),
        "parse_errors": sum(1 for e in trace.events if e.parse_error),
        "stop_reason": trace.header.stop_reason,
        "capabilities": list(task.metadata.capabilities),
        "compound": task.metadata.compound,
    }


def _nullmean(rs: list[dict], key: str):
    vals = [r[key] for r in rs if r[key] is not None]
    return statistics.mean(vals) if vals else None


def _nullrate(rs: list[dict], key: str):
    vals = [r[key] for r in rs if r[key] is not None]
    return sum(vals) / len(vals) if vals else None


def aggregate(rows: list[dict]) -> dict:
    """Board keys are system@origin — fixture/tts/human_studio/human_wild
    NEVER pool into one headline row (SCENARIOS.md provenance rule)."""
    by_sys: dict[str, list[dict]] = {}
    for r in rows:
        by_sys.setdefault(f"{r['system_id']}@{r['origin']}", []).append(r)

    board = {}
    for sys_id, rs in by_sys.items():
        # pass@1: mean exact over trials
        n, k = len(rs), sum(r["exact"] for r in rs)
        lo, hi = wilson(int(k), n)
        # pass^k: all trials of each task pass
        by_task: dict[str, list[dict]] = {}
        for r in rs:
            by_task.setdefault(r["task_id"], []).append(r)
        pk = sum(all(t["exact"] == 1.0 for t in v) for v in by_task.values()) / len(by_task)
        lat = sorted(r["latency_ms"] for r in rs if r["latency_ms"] is not None)
        board[sys_id] = {
            "n_trials": n, "n_tasks": len(by_task),
            "pass_at_1": k / n, "ci95": [lo, hi],
            "pass_all_trials": pk,
            "item_f1": _nullmean(rs, "item_f1"),
            "item_f1_n": sum(r["item_f1"] is not None for r in rs),
            "mod_f1": _nullmean(rs, "mod_f1"),
            "mod_f1_n": sum(r["mod_f1"] is not None for r in rs),
            "tap_distance": statistics.mean(r["tap_distance"] for r in rs),
            "latency_p50_ms": statistics.median(lat) if lat else None,
            "latency_p95_ms": lat[int(0.95 * (len(lat) - 1))] if lat else None,
            "wasted_mutations": _nullmean(rs, "wasted_mutations"),
            "wasted_mutations_n": sum(r["wasted_mutations"] is not None for r in rs),
            "phantom_rate": _nullrate(rs, "phantom"),
            "cop_out_rate": _nullrate(rs, "cop_out"),
            "cop_out_n": sum(r["cop_out"] is not None for r in rs),
            "guessing_rate": _nullrate(rs, "guessed"),
            "guessing_n": sum(r["guessed"] is not None for r in rs),
            "parse_error_rate": sum(r["parse_errors"] for r in rs) / n,
        }
        # cost-to-outcome: spend over all priced rows vs verified outcomes.
        # n/a when any row is unpriced — never silently zero.
        cost_rows = [r["cost_usd"] for r in rs]
        if any(c is None for c in cost_rows):
            board[sys_id].update({"cost_total_usd": None, "cost_per_1k_exact": None,
                                  "cost_per_1k_passk": None, "cost_n": sum(c is not None for c in cost_rows)})
        else:
            spend = sum(cost_rows)
            exact_n = sum(r["exact"] for r in rs)
            passk_tasks = sum(all(t["exact"] == 1.0 for t in v) for v in by_task.values())
            board[sys_id].update({
                "cost_total_usd": spend,
                "cost_per_1k_exact": (spend / exact_n * 1000) if exact_n else None,
                "cost_per_1k_passk": (spend / passk_tasks * 1000) if passk_tasks else None,
                "cost_n": len(cost_rows),
            })
    return board


def compare(rows: list[dict], a: str, b: str) -> dict:
    """Paired McNemar on matching (task_id, trial_idx)."""
    def vec(s):
        return {(r["task_id"], r["trial_idx"]): r["exact"] for r in rows if r["system_id"] == s}
    va, vb = vec(a), vec(b)
    disc = [(va[k], vb[k]) for k in va.keys() & vb.keys() if va[k] != vb[k]]
    bc = sum(1 for x, y in disc if x == 1.0), sum(1 for x, y in disc if x == 0.0)
    return {"a": a, "b": b, "a_only": bc[0], "b_only": bc[1],
            "discordant": len(disc), "p": mcnemar_p(bc[0], bc[1])}


# ---------- cli ----------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("traces", type=Path, nargs="?", default=Path("traces"),
                        help="dir of trace.jsonl files (default: ./traces)")
    ap.add_argument("--dataset", type=Path, default=Path("dataset"))
    ap.add_argument("--compare", nargs=2, metavar=("SYS_A", "SYS_B"))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--include-fixtures", action="store_true",
                    help="include audio_origin=fixture tasks (harness self-test only)")
    args = ap.parse_args()

    menus = {p.stem: load_menu(p) for p in (args.dataset / "menus").glob("*.json")}
    tasks = {p.parent.name: load_task(p)
             for p in (args.dataset / "tasks").glob("*/task.json")}

    pricing = load_pricing()
    rows, skipped = [], []
    for tp in sorted(args.traces.rglob("*.jsonl")):
        trace = load_trace(tp)
        task = tasks.get(trace.header.task_id)
        if task is None:
            skipped.append((tp.name, trace.header.task_id, "no fixture"))
            continue
        # SCENARIOS.md §6: harness-test fixture audio never pools into boards
        if task.metadata.audio_origin == "fixture" and not args.include_fixtures:
            skipped.append((tp.name, trace.header.task_id, "fixture origin"))
            continue
        rows.append(per_trace_row(trace, task, menus[task.menu_id], pricing))

    board = aggregate(rows)
    out = {"board": board, "rows": rows, "skipped": skipped}
    if args.compare:
        out["compare"] = compare(rows, *args.compare)

    if args.json:
        print(json.dumps(out, indent=2, default=str))
        return 0

    if args.include_fixtures:
        print("*** [CALIBRATION FIXTURES INCLUDED] — fixture-origin rows are harness")
        print("***  calibration data, NOT benchmark results. Never publish pooled.")
        print()
    hdr = f"{'system@origin':<30} {'pass@1':>7} {'CI95':>15} {'pass^k':>7} {'itemF1':>11} {'modF1':>11} {'tap':>5} {'p50ms':>7} {'copout':>7} {'guess':>6} {'phant':>6} {'waste':>5} {'$/1kord':>8}"
    print(hdr)
    print("-" * len(hdr))
    def f1(v, n):
        return f"{v*100:>5.1f}/n{n:<2}" if v is not None else f"{'—':>5}/n{n:<2}"
    for s, b in sorted(board.items(), key=lambda kv: (kv[0].split('@')[1], -kv[1]["pass_at_1"])):
        ci = f"{b['ci95'][0]*100:.1f}-{b['ci95'][1]*100:.1f}%"
        lat = f"{b['latency_p50_ms']:.0f}" if b["latency_p50_ms"] is not None else "-"
        def rate(v, n_):
            return f"{v*100:>4.0f}/n{n_}" if v is not None else "  n/a"
        co = rate(b["cop_out_rate"], b["cop_out_n"])
        gu = rate(b["guessing_rate"], b["guessing_n"])
        ph = f"{b['phantom_rate']*100:.0f}" if b["phantom_rate"] is not None else "n/a"
        wa = f"{b['wasted_mutations']:.2f}" if b["wasted_mutations"] is not None else "n/a"
        ck = f"{b['cost_per_1k_exact']:>7.1f}" if b.get("cost_per_1k_exact") is not None else "    n/a"
        print(f"{s:<30} {b['pass_at_1']*100:>6.1f}% {ci:>15} {b['pass_all_trials']*100:>6.1f}% "
              f"{f1(b['item_f1'], b['item_f1_n']):>11} {f1(b['mod_f1'], b['mod_f1_n']):>11} {b['tap_distance']:>5.2f} "
              f"{lat:>7} {co:>7} {gu:>6} {ph:>6} {wa:>5} {ck:>8}")
    # per-capability breakdown for isolated (non-compound) tagged tasks
    cap_rows = [r for r in rows if r.get("capabilities") and not r.get("compound")]
    if cap_rows:
        caps = sorted({c for r in cap_rows for c in r["capabilities"]})
        syss = sorted({f"{r['system_id']}@{r['origin']}" for r in cap_rows})
        print()
        print("per-capability exact% (isolated tasks only, compound=false):")
        hdr2 = f"{'system@origin':<30}" + "".join(f"{c[:14]:>16}" for c in caps)
        print(hdr2)
        print("-" * len(hdr2))
        for s in syss:
            cells = []
            for c in caps:
                rr = [r for r in cap_rows
                      if f"{r['system_id']}@{r['origin']}" == s and c in r["capabilities"]]
                cells.append(f"{sum(r['exact'] for r in rr)/len(rr)*100:5.0f}%/n{len(rr):<3}   " if rr else f"{'—':>16}")
            print(f"{s:<30}" + "".join(cells))

    for nm, tid, why in skipped:
        print(f"skipped ({why}): {nm} task={tid}")
    if args.compare:
        c = out["compare"]
        print(f"\nMcNemar {c['a']} vs {c['b']}: {c['a_only']}/{c['b_only']} "
              f"discordant, p={c['p']:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
