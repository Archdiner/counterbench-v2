"""counterbench v2 — isolated-hard-v1 sweep report builder (section 11).
Per-capability exact% matrix + overall metrics + autopsy."""
import json, math, sys
from pathlib import Path

CAPS = ["row_split", "abs_rel_qty", "impossible_combo", "allergen_implicit", "ambiguous_target", "long_horizon"]
SYSTEMS = [
    ('cascade-deepgram+gpt-6-luna', 'luna cascade (nova-3, no keyterms)'),
    ('cascade-deepgram+gpt-6.1-sol', 'sol cascade (nova-3)'),
    ('openai-gpt-audio-1.5', 'gpt-audio-1.5 (native)'),
    ('inkling-batch', 'inkling-batch (native)'),
    ('cascade-text+gpt-6-luna', 'luna TEXT-ORACLE (ceiling)'),
    ('openaudio-gemma4-e4b', 'gemma4-e4b (native)'),
    ('openaudio-lfm3-audio-2b', 'lfm3-audio-2b (native)'),
    ('openaudio-qwen25-omni-7b', 'qwen2.5-omni-7b (fallback)'),
    ('openaudio-gemma4-e2b', 'gemma4-e2b (native)'),
    ('cascade-text+gpt-6.1-sol', 'sol TEXT-ORACLE'),
]

def main():
    rows = json.load(open('results/rows_v2.json'))  # committed deterministic regrade — regenerate: python3 stats.py
    rows = [r for r in rows if r['task_id'].startswith('h')]
    meta = {p.parent.name: json.load(open(p))['metadata']
            for p in Path('dataset/tasks').glob('h*/task.json')}
    per = {}
    for s, _ in SYSTEMS:
        per[s] = {r['task_id']: r for r in rows if r['system_id'] == s}

    # per-capability matrix
    print("per-capability exact% (n=12 per cell):")
    hdr = f"{'system':32}" + "".join(f"{c[:11]:>12}" for c in CAPS) + f"{'ALL':>7}"
    print(hdr)
    matrix = {}
    for s, label in SYSTEMS:
        if not per.get(s): continue
        cells = []
        matrix[s] = {}
        for c in CAPS:
            ts = [t for t in per[s] if meta.get(t, {}).get('capabilities') == [c]]
            x = sum(1 for t in ts if per[s][t]['exact']) / len(ts) * 100 if ts else 0
            matrix[s][c] = (x, len(ts))
            cells.append(f"{x:8.0f}%/{len(ts):<2d}")
        allx = sum(1 for r in per[s].values() if r['exact']) / len(per[s]) * 100
        matrix[s]['ALL'] = allx
        print(f"{label[:32]:32}" + "".join(f"{c:>12}" for c in cells) + f"{allx:6.0f}%")

    # overall metrics table
    print("\noverall metrics:")
    print(f"{'system':32}{'exact':>6}{'itemF1':>7}{'modF1':>7}{'tap':>6}{'copout':>8}{'guess':>7}{'p50':>6}{'p95':>6}{'$/1k':>8}")
    overall = {}
    for s, label in SYSTEMS:
        rr = list(per.get(s, {}).values())
        if not rr: continue
        def stat(key):
            vals = [r[key] for r in rr if r.get(key) is not None]
            return sum(vals)/len(vals) if vals else None
        allx = sum(1 for r in rr if r['exact'])/len(rr)*100
        if1, mf1, tap = stat('item_f1'), stat('mod_f1'), stat('tap_distance')
        copr, gsr = stat('cop_out'), stat('guessed')
        lats = sorted(r['latency_ms'] for r in rr if r.get('latency_ms'))
        p50 = lats[len(lats)//2] if lats else 0
        p95 = lats[int(len(lats)*0.95)-1] if lats else 0
        cost = sum(r.get('cost_usd') or 0 for r in rr)
        nver = sum(1 for r in rr if r['exact'])
        per1k = cost/max(nver,1)*1000 if cost else None
        overall[s] = dict(allx=allx, copr=copr, cost=cost, per1k=per1k)
        print(f"{label[:32]:32}{allx:5.0f}%{(if1 or 0)*100:6.1f}{(mf1 or 0)*100:6.1f}{tap or 0:6.3f}"
              f"{(copr or 0)*100:6.0f}%{(gsr or 0)*100:6.0f}%{p50:6.0f}{p95:6.0f}"
              + (f"${per1k:7.2f}" if per1k else "     n/a"))
    json.dump({'matrix': matrix, 'overall': overall}, open('/tmp/hard_table.json','w'), indent=1, default=str)
    return per, meta

if __name__ == '__main__':
    main()
