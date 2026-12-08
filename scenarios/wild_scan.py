"""CounterBench v2 — R5-wild tape inventory scanner.

  python3 scenarios/wild_scan.py   ->  dataset/wild_candidates.json

Triages v1 real counter clips for candidate UNINTERRUPTED customer
opening orders (~5-15 s, cut strictly before any employee speaks).

HARD RULES:
  - no gold is invented: expected_state stays null, needs_human_label true
  - windows are ESTIMATES from transcript turn structure + energy scan,
    for a human to verify and trim, not final cuts
  - speaker roles in v1 transcripts are unlabeled ("Speaker 0/1/2") —
    role guesses here are heuristic and flagged as such
"""
from __future__ import annotations

import json
import re
import sys
import wave
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parent.parent
V1 = Path.home() / "Desktop" / "evals-hackathon" / "data" / "real"
OUT = ROOT / "dataset" / "wild_candidates.json"
SR = 16000

# ordering-intent phrases: evidence a turn-block carries an actual order
ORDER_PAT = re.compile(r"\b(can i get|could i get|i'll have|i'll take|can i have|"
                       r"gonna get|let me get|give me|i want|do a|get a|get two|get the)\b", re.I)
# cashier-tell phrases: evidence a voice is the employee, not the customer
CASHIER_PAT = re.compile(r"\b(can i take your order|how are you|what size|for here|"
                         r"you want|do you want|that's it\?|anything else|what do you want)\b", re.I)

WPS = 2.8  # rough conversational words-per-second for duration estimates


def clip_stats(path: Path) -> dict:
    with wave.open(str(path), "rb") as w:
        n, sr = w.getnframes(), w.getframerate()
        x = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32)
    win = sr // 10
    nw = len(x) // win
    rms = 20 * np.log10(np.maximum(
        np.sqrt((x[:nw * win].reshape(nw, win) ** 2).mean(axis=1)), 1) / 32768)
    floor = np.percentile(rms, 10)
    speech = np.percentile(rms, 90)
    return {"duration_ms": int(n / sr * 1000),
            "est_snr_db": round(float(speech - floor), 1) if speech > floor else 0.0}


def turns(txt: str) -> list[dict]:
    out = []
    for ln in txt.splitlines():
        m = re.match(r"Speaker (\d+):\s*(.+)", ln.strip())
        if m:
            out.append({"speaker": int(m.group(1)), "text": m.group(2).strip()})
    return out


def opening_block(turns_: list[dict]) -> dict:
    """The first consecutive same-speaker block. Role guessed by content."""
    if not turns_:
        return {"speaker": None, "text": "", "est_ms": 0, "n_turns": 0,
                "has_order_intent": False, "cashier_tell": False}
    spk = turns_[0]["speaker"]
    block = []
    for t in turns_:
        if t["speaker"] != spk:
            break
        block.append(t["text"])
    text = " ".join(block)
    words = len(text.split())
    return {"speaker": spk, "text": text[:220], "est_ms": int(words / WPS * 1000),
            "n_turns": len(block),
            "has_order_intent": bool(ORDER_PAT.search(text)),
            "cashier_tell": bool(CASHIER_PAT.search(text))}


def main() -> None:
    cands = []
    for rec in ("rec24", "rec25"):
        spec = yaml.safe_load((V1 / rec / "tasks.yaml").read_text())
        venue = {"rec24": "smpl_burger", "rec25": "qahwah_house"}[rec]
        for t in spec["tasks"]:
            tid = t["id"]
            clip = V1 / rec / t["clip"]
            txt_path = V1 / rec / "transcripts" / f"{tid}.txt"
            if not clip.exists() or not txt_path.exists():
                continue
            st = clip_stats(clip)
            block = opening_block(turns(txt_path.read_text()))
            dur_ms = st["duration_ms"]
            # candidate window: clip-relative, start at 0 (clips open at the
            # episode boundary), end at the estimated end of the opening
            # customer block — ONLY meaningful if the opener plausibly is
            # the customer and runs long enough
            plausible_customer = block["has_order_intent"] or not block["cashier_tell"]
            long_enough = 4000 <= block["est_ms"]
            clean = bool(plausible_customer and long_enough and block["est_ms"] <= 20000)
            cands.append({
                "task_ref": tid,
                "venue": venue,
                "source_clip": str(clip),
                "full_tape": str(V1 / rec / ("full.m4a" if rec == "rec24" else "full.mp3")),
                "tape_start_sec": t.get("start_sec"), "tape_end_sec": t.get("end_sec"),
                "clip_duration_ms": dur_ms,
                "suggested_start_ms": 0,
                "suggested_end_ms": min(block["est_ms"], dur_ms) if clean else None,
                "est_snr_db": st["est_snr_db"],
                "v1_family": t.get("family"),
                "v1_tests": (t.get("tests") or "")[:200],
                "opening_block_est_ms": block["est_ms"],
                "opening_block_text": block["text"],
                "opener_plausibly_customer": plausible_customer,
                "clean_pre_cashier_cut": clean,
                "menu_id": None,
                "initial_state": [],
                "expected_state": None,          # NEVER invented
                "expected_flags": None,          # NEVER invented
                "needs_human_label": True,
                "notes": "window estimated from transcript turn structure "
                         "(unlabeled speakers) + ~2.8 words/sec; verify by ear "
                         "before cutting",
            })
    OUT.write_text(json.dumps({"generated_by": "scenarios/wild_scan.py",
                               "rule": "no gold invented; all entries need human labels",
                               "candidates": cands}, indent=2) + "\n")
    usable = [c for c in cands if c["clean_pre_cashier_cut"]]
    print(f"{len(cands)} clips triaged, {len(usable)} plausible clean openers")
    for c in usable:
        print(f"  {c['task_ref']}: ~{c['suggested_end_ms']}ms opener, snr~{c['est_snr_db']}dB [{c['v1_family']}]")


if __name__ == "__main__":
    sys.exit(main() or 0)
