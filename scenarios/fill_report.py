"""counterbench v2 — fill sweep report builder (section 10).

Reads regrade rows + task metadata, emits the full §10 markdown:
comparison table, modality tax, accent breakdown, McNemar, frontier, autopsy.
"""
import json, math, sys
from pathlib import Path
from itertools import combinations

def load_rows():
    rows = json.load(open('results/rows_v2.json'))  # committed deterministic regrade — regenerate: python3 stats.py
    return [r for r in rows if r['task_id'].startswith('f')]

def task_meta():
    out = {}
    for p in Path('dataset/tasks').glob('f*/task.json'):
        t = json.load(open(p))
        out[p.parent.name] = t['metadata']
    return out

def regime_of(tid): return int(tid.rsplit('-r',1)[1])

def exact_rows(rows, sysid):
    return {r['task_id']: r for r in rows if r['system_id']==sysid}

def stat(rows, key):
    vals = [r[key] for r in rows if r.get(key) is not None]
    return (sum(vals)/len(vals), len(vals)) if vals else (None, 0)

def mcnemar(a, b):
    """exact binomial on discordant pairs"""
    both = sorted(set(a) & set(b))
    d01 = sum(1 for t in both if a[t]['exact'] and not b[t]['exact'])
    d10 = sum(1 for t in both if not a[t]['exact'] and b[t]['exact'])
    n = d01 + d10
    if n == 0: return (d01, d10, 1.0)
    k = min(d01, d10)
    p = min(1.0, sum(math.comb(n,i) for i in range(0,k+1)) * 2 / 2**n)
    return (d01, d10, p)

def main():
    rows = load_rows()
    meta = task_meta()
    systems = ['cascade-deepgram+gpt-6-luna','cascade-deepgram+gpt-6.1-sol',
               'openai-gpt-audio-1.5','inkling-batch','cascade-text+gpt-6-luna',
               'openaudio-gemma4-e4b','openaudio-lfm3-audio-2b',
               'openaudio-qwen25-omni-7b','openaudio-gemma4-e2b','cascade-text+gpt-6.1-sol']
    label = {'cascade-deepgram+gpt-6-luna':'luna cascade (nova-3, no keyterms)',
             'cascade-deepgram+gpt-6.1-sol':'sol cascade (nova-3)',
             'openai-gpt-audio-1.5':'gpt-audio-1.5 (native)',
             'inkling-batch':'inkling-batch (native)',
             'cascade-text+gpt-6-luna':'luna TEXT-ORACLE (ceiling)',
             'openaudio-gemma4-e4b':'gemma4-e4b (native)',
             'openaudio-lfm3-audio-2b':'lfm3-audio-2b (native)',
             'openaudio-qwen25-omni-7b':'qwen2.5-omni-7b (fallback)',
             'openaudio-gemma4-e2b':'gemma4-e2b (native)',
             'cascade-text+gpt-6.1-sol':'sol TEXT-ORACLE'}
    per = {s: exact_rows(rows, s) for s in systems}

    out = []
    out.append("```")
    out.append(f"{'system':34} {'r0':>3} {'r1':>3} {'r2':>3} {'r3':>3} {'r4':>3} {'all':>4} {'itF1':>5} {'modF1':>5} {'tap':>5} {'cop':>5} {'gss':>5} {'p50':>5} {'p95':>5} {'$/1k':>7}")
    table = {}
    for s in systems:
        rr = per[s]
        if not rr: continue
        by_reg = {}
        for reg in range(5):
            rt = [r for t,r in rr.items() if regime_of(t)==reg]
            by_reg[reg] = sum(1 for r in rt if r['exact'])/len(rt)*100 if rt else 0
        allx = sum(1 for r in rr.values() if r['exact'])/len(rr)*100
        if1,_ = stat(list(rr.values()),'item_f1')
        mf1,_ = stat(list(rr.values()),'mod_f1')
        tap,_ = stat(list(rr.values()),'tap_distance')
        copr, copn = stat(list(rr.values()),'cop_out')
        gsr, gsn = stat(list(rr.values()),'guessed')
        lats = sorted(r['latency_ms'] for r in rr.values() if r.get('latency_ms'))
        p50 = lats[len(lats)//2] if lats else 0
        p95 = lats[int(len(lats)*0.95)] if lats else 0
        cost = sum(r.get('cost_usd') or 0 for r in rr.values())
        n_ver = sum(1 for r in rr.values() if r['exact'])
        per1k = cost/max(n_ver,1)*1000 if cost else None
        table[s] = dict(by_reg=by_reg, allx=allx, if1=if1, mf1=mf1, tap=tap,
                        copr=copr, copn=copn, gsr=gsr, gsn=gsn, p50=p50, p95=p95,
                        cost=cost, per1k=per1k, n=len(rr))
        out.append(f"{label[s][:34]:34} " +
                   " ".join(f"{by_reg[r]:3.0f}" for r in range(5)) +
                   f" {allx:4.0f} {(if1 or 0)*100:5.1f} {(mf1 or 0)*100:5.1f} {tap or 0:5.3f} "
                   f"{(copr or 0)*100:4.0f}% {(gsr or 0)*100:4.0f}% {p50:5.0f} {p95:5.0f} " +
                   (f"${per1k:6.2f}" if per1k else "    n/a"))
    out.append("```")
    print("\n".join(out))
    # save machine-readable for the report writer
    json.dump({s: {k:(v if not isinstance(v,dict) else v) for k,v in table[s].items()} for s in table},
              open('/tmp/fill_table.json','w'), indent=1)

    # modality tax
    tex = per.get('cascade-text+gpt-6-luna',{})
    lun = per.get('cascade-deepgram+gpt-6-luna',{})
    if tex and lun:
        tex_x = sum(1 for r in tex.values() if r['exact'])/len(tex)*100
        r0 = [r for t,r in lun.items() if regime_of(t)==0]
        r0_x = sum(1 for r in r0 if r['exact'])/len(r0)*100
        print(f"\nmodality tax: text-ceiling {tex_x:.0f}% vs R0 {r0_x:.0f}% = {tex_x-r0_x:.0f}pt pipeline loss on CLEAN audio")

    # accent breakdown
    print("\naccent-group exact% per system (n per group):")
    groups = ['north_american','east_asian','south_asian','british','australian']
    hdr = f"{'system':28}" + "".join(f"{g[:12]:>14}" for g in groups)
    print(hdr)
    acc = {}
    for s in systems:
        if not per[s]: continue
        cells = []
        acc[s] = {}
        for g in groups:
            gt = [t for t in per[s] if meta.get(t,{}).get('accent_group')==g]
            x = sum(1 for t in gt if per[s][t]['exact'])/len(gt)*100 if gt else 0
            acc[s][g] = (x, len(gt))
            cells.append(f"{x:5.0f}%/{len(gt):<3d}    ")
        print(f"{label[s][:28]:28}" + "".join(cells))
    json.dump(acc, open('/tmp/fill_accent.json','w'), indent=1)

    # mcnemar matrix
    print("\nMcNemar p-values (wins>losses):")
    real = [s for s in systems if s != 'cascade-text+gpt-6-luna' and per.get(s)]
    print(f"{'':22}" + "".join(f"{label[s][:14]:>16}" for s in real))
    mc = {}
    for a in real:
        row = []
        for b in real:
            if a==b: row.append(f"{'—':>16}"); continue
            wa, wb, p = mcnemar(per[a], per[b])
            mc[f"{a}|{b}"] = (wa,wb,p)
            sig = "**" if p<0.05 else "  "
            row.append(f"{wa}>{wb} p={p:.2f}{sig}"[:16].rjust(16))
        print(f"{label[a][:22]:22}" + "".join(row))
    json.dump(mc, open('/tmp/fill_mc.json','w'))

if __name__ == '__main__':
    main()
