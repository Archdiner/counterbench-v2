"""Build hf_export/ deterministically from committed artifacts.
No network, no external calls. Outputs:
  hf_export/hard.jsonl, fill.jsonl   task definitions (no audio bytes; sha256 refs)
  hf_export/menu.json                menu definitions
  hf_export/results_v2_core.jsonl    2,210 scored runs
  hf_export/results_v2_ablations.jsonl  174 causal ablation runs (102 exp2 + 72 exp3)
  hf_export/README.md                dataset card (YAML frontmatter)
  hf_export/CHECKSUMS.sha256         manifest
"""
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "hf_export"

def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()

def load_task(td: Path) -> dict:
    spec = json.load(open(td / "task.json"))
    clip = td / "clip.wav"
    script = td / "script.txt"
    spec["clip_sha256"] = sha256_bytes(clip.read_bytes()) if clip.exists() else None
    spec["clip_bytes"] = clip.stat().st_size if clip.exists() else 0
    spec["transcript"] = script.read_text().strip() if script.exists() else None
    spec.pop("audio_path", None)
    return spec

def main():
    OUT.mkdir(exist_ok=True)
    rows = json.load(open(ROOT / "results" / "rows_v2.json"))
    board_tasks = sorted({r["task_id"] for r in rows})

    written = {}
    for split in ("hard", "fill"):
        lines = []
        for tid in board_tasks:
            if (split == "hard") != tid.startswith("h"):
                continue
            td = ROOT / "dataset" / "tasks" / tid
            if not td.exists():
                continue
            lines.append(json.dumps(load_task(td), sort_keys=True))
        payload = ("\n".join(lines) + "\n").encode()
        (OUT / f"{split}.jsonl").write_bytes(payload)
        written[f"{split}.jsonl"] = len(lines)

    menus = {}
    for mp in sorted((ROOT / "dataset" / "menus").glob("*.json")):
        menus[mp.stem] = json.load(open(mp))
    payload = json.dumps(menus, indent=1, sort_keys=True).encode()
    (OUT / "menu.json").write_bytes(payload)
    written["menu.json"] = len(menus)

    core = sorted(rows, key=lambda r: (r["system_id"], r["task_id"], r.get("trial_idx") or 0))
    payload = ("\n".join(json.dumps(r, sort_keys=True) for r in core) + "\n").encode()
    (OUT / "results_v2_core.jsonl").write_bytes(payload)
    written["results_v2_core.jsonl"] = len(core)

    abl = []
    for fp in sorted((ROOT / "results" / "ablations").glob("*/*.jsonl")):
        exp = fp.parent.name
        for line in open(fp):
            r = json.loads(line)
            slim = {
                "experiment": exp,
                "variant": r.get("variant"),
                "system": (r.get("system") or r.get("system_id") or "").split("::")[0],
                "task_id": r.get("task_id"),
                "scores": r.get("scores"),
                "n_events": (r.get("trace") or {}).get("header", {}).get("n_events"),
                "n_parse_errors": (r.get("trace") or {}).get("n_parse_errors"),
            }
            abl.append(slim)
    payload = ("\n".join(json.dumps(r, sort_keys=True) for r in abl) + "\n").encode()
    (OUT / "results_v2_ablations.jsonl").write_bytes(payload)
    written["results_v2_ablations.jsonl"] = len(abl)

    # parquet mirrors: nested fields serialized as JSON strings for a flat schema
    import pyarrow as pa
    import pyarrow.parquet as pq

    def write_parquet(rows_in, path):
        keys = sorted({k for r in rows_in for k in r})
        cols = {}
        for k in keys:
            vals = []
            for r in rows_in:
                v = r.get(k)
                if isinstance(v, (dict, list)):
                    vals.append(json.dumps(v, sort_keys=True) if v is not None else None)
                else:
                    vals.append(v)
            cols[k] = vals
        pq.write_table(pa.table(cols), path)

    for split in ("hard", "fill"):
        recs = [json.loads(l) for l in open(OUT / f"{split}.jsonl")]
        write_parquet(recs, OUT / f"{split}.parquet")
        written[f"{split}.parquet"] = len(recs)
    write_parquet(core, OUT / "results_v2_core.parquet")
    written["results_v2_core.parquet"] = len(core)
    write_parquet(abl, OUT / "results_v2_ablations.parquet")
    written["results_v2_ablations.parquet"] = len(abl)

    # checksums over data files (README written after, not hashed into itself)
    lines = []
    for fn in sorted(written):
        digest = sha256_bytes((OUT / fn).read_bytes())
        lines.append(f"{digest}  {fn}")
    (OUT / "CHECKSUMS.sha256").write_text("\n".join(lines) + "\n")
    print(json.dumps(written, indent=1))
    print("-> hf_export/ built")

if __name__ == "__main__":
    main()
