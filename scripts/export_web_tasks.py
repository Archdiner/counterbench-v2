"""Build the compact data blob for the v2 main page from committed counterbench-v2 artifacts."""
import json, glob, os, subprocess, collections
from pathlib import Path

R = Path.home() / "Desktop/counterbench-v2"
SITE = Path.home() / "Desktop/counterops-viz"
OUT = SITE / "v2_tasks.json"

TDIR = {
    "openai-gpt-audio-1.5": "openai-gpt-audio-1.5",
    "cascade-text+gpt-6.1-sol": "cascade-textoracle+gpt-6.1-sol",
    "cascade-text+gpt-6-luna": "cascade-textoracle+gpt-6-luna",
    "cascade-deepgram+gpt-6.1-sol": "cascade-deepgram+gpt-6.1-sol",
    "cascade-deepgram+gpt-6-luna": "cascade-deepgram+gpt-6-luna",
    "inkling-batch": "inkling-batch",
    "openaudio-gemma4-e4b": "openaudio-gemma4-e4b",
    "openaudio-gemma4-e2b": "openaudio-gemma4-e2b",
    "openaudio-lfm3-audio-2b": "openaudio-lfm3-audio-2b",
    "openaudio-qwen25-omni-7b": "openaudio-qwen25-omni-7b",
}
board = json.load(open(SITE / "v2_scoreboard.json"))
LBL = {s["id"]: s["label"] for s in board["systems"]}
rows = json.load(open(R / "results/rows_v2.json"))
RW = {(r["task_id"], r["system_id"]): r for r in rows}

menus = {m: json.load(open(R / f"dataset/menus/{m}.json")) for m in ("smpl", "qahwah")}
NAMES, DEF = {}, {}
for m in menus.values():
    for it in m["items"]:
        NAMES[it["id"]] = it["name"]
        DEF[it["id"]] = it.get("default_mods") or []

def task(tid):
    d = R / "dataset/tasks" / tid
    t = json.load(open(d / "task.json"))
    sp = d / "script.txt"
    return t, (sp.read_text().strip() if sp.exists() else "")

def dur(p):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]).strip())

def read_trace(sid, tid):
    fp = R / "traces" / TDIR[sid] / f"{tid}-t0.jsonl"
    if not fp.exists():
        return None, []
    L = [json.loads(l) for l in open(fp) if l.strip()]
    return (L[0], L[1:]) if L else (None, [])

def slim_cart(c):
    return [[x["sku_id"], x["qty"], sorted(x.get("mods") or [])] for x in (c or [])]

def flags_of(ev):
    out = []
    for e in ev:
        if e.get("outcome_type") in ("clarification", "unavailable", "empty_noop"):
            rc = e.get("raw_call") or {}
            a = rc.get("args") or {}
            v = a.get("missing_slot") or a.get("raw_phrase") or ""
            out.append({"clarification": "clarify", "unavailable": "unavailable", "empty_noop": "no-op"}[e["outcome_type"]] + (": " + str(v) if v else ""))
    return out

hard = []
for d in sorted(glob.glob(str(R / "dataset/tasks/h*"))):
    tid = os.path.basename(d)
    t, s = task(tid)
    m = t["metadata"]
    res = {}
    for sid in TDIR:
        r = RW.get((tid, sid))
        if not r:
            continue
        h, ev = read_trace(sid, tid)
        cart = ev[-1]["state_after"] if ev else t.get("initial_state") or []
        heard = (h or {}).get("usage", {}).get("stt_transcript")
        calls = []
        for e in ev[:8]:
            rc = e.get("raw_call") or {}
            calls.append([rc.get("name"), rc.get("args"), e.get("parse_error")])
        res[LBL[sid]] = {
            "ok": int(r["exact_state"] == 1), "st": int(r["exact_strict"] == 1),
            "cart": slim_cart(cart), "ev": r["n_events"], "pe": r["parse_errors"],
            "tap": r["tap_distance"], "lat": r["latency_ms"], "run": int(bool(r["runaway"])),
            "fl": flags_of(ev), "calls": calls, "heard": heard,
        }
    hard.append({
        "id": tid, "cap": m["capabilities"][0], "reg": tid[-2:].upper(), "sub": m.get("subtype"),
        "acc": m.get("accent"), "voice": m.get("voice_name"), "menu": t["menu_id"],
        "say": s, "init": slim_cart(t.get("initial_state")), "gold": slim_cart(t["expected_state"]),
        "gflags": t.get("expected_flags") or [], "dur": round(dur(Path(d) / t["audio_path"]), 1), "res": res,
    })

# fill: per event tag x system, and per regime x system
fill_tag = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0]))
fill_reg = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0]))
fill_tasks = {}
for d in sorted(glob.glob(str(R / "dataset/tasks/f*"))):
    tid = os.path.basename(d)
    t, s = task(tid)
    fill_tasks[tid] = (t, s)
    tag = t["metadata"]["event_tags"][0]
    for sid in TDIR:
        r = RW.get((tid, sid))
        if not r:
            continue
        ok = int(r["exact_state"] == 1)
        fill_tag[tag][LBL[sid]][0] += ok; fill_tag[tag][LBL[sid]][1] += 1
        fill_reg[tid[-2:].upper()][LBL[sid]][0] += ok; fill_reg[tid[-2:].upper()][LBL[sid]][1] += 1

# pick a representative fill clip per tag: clean or R1, mid-difficulty (most discriminating)
EX = {}
for tag in fill_tag:
    best = None
    for tid, (t, s) in fill_tasks.items():
        if t["metadata"]["event_tags"][0] != tag:
            continue
        oks = [RW[(tid, sid)]["exact_state"] for sid in TDIR if (tid, sid) in RW]
        k = sum(oks)
        score = abs(k - 5) + (0 if tid.endswith(("r0", "r1")) else 1.5) + (0 if len(s) > 25 else 2)
        if best is None or score < best[0]:
            best = (score, tid)
    tid = best[1]
    t, s = fill_tasks[tid]
    EX[tag] = {"id": tid, "say": s, "sub": t["metadata"].get("subtype"), "acc": t["metadata"].get("accent"),
               "voice": t["metadata"].get("voice_name"), "init": slim_cart(t.get("initial_state")),
               "gold": slim_cart(t["expected_state"]), "gflags": t.get("expected_flags") or [],
               "res": {LBL[sid]: int(RW[(tid, sid)]["exact_state"] == 1) for sid in TDIR if (tid, sid) in RW}}

t, s = task("f064-r2")
EX["_idiom"] = {"id": "f064-r2", "say": s, "gold": slim_cart(t["expected_state"]),
                "res": {LBL[sid]: int(RW[("f064-r2", sid)]["exact_state"] == 1) for sid in TDIR}}

# spine: pick s-script for regime ladder
spine = {}
for d in sorted(glob.glob(str(R / "dataset/tasks/s*"))):
    tid = os.path.basename(d)
    t, s = task(tid)
    spine.setdefault(tid.split("-")[0], {"say": s, "gold": slim_cart(t["expected_state"]), "regs": []})["regs"].append(tid)

blob = {
    "hard": hard,
    "fillTag": {k: {s: v for s, v in d.items()} for k, d in fill_tag.items()},
    "fillReg": {k: {s: v for s, v in d.items()} for k, d in fill_reg.items()},
    "fillEx": EX, "names": NAMES, "defs": DEF, "meta": {"systems": [LBL[s] for s in TDIR]},
    "spine": {k: v for k, v in spine.items()},
}
OUT.write_text(json.dumps(blob, separators=(",", ":")))
print(OUT.stat().st_size, len(hard), {k: v["id"] for k, v in EX.items()})
print({k: (v["say"][:50], v["regs"]) for k, v in list(spine.items())[:10]})
