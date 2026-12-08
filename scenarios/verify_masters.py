#!/usr/bin/env python3
"""Master intelligibility verification — the metagrader loop for TTS fixtures.

A TTS master that a reference STT cannot transcribe is not testing what
it claims to test: s09-v1 rendered "a matcha" in the Kathy voice and TWO
independent STT systems heard "wrapped up" / "a matchup". The clip was
silently measuring nothing.

  python3 scenarios/verify_masters.py            # all r0 masters
  python3 scenarios/verify_masters.py --strict   # exit 1 on any miss

Requires DEEPGRAM_API_KEY. Network-dependent by nature — this is a
build-time audit tool, not a CI invariant.
"""
import argparse
import re
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from adapters.keys import resolve_key  # noqa: E402


def transcript_of(wav: Path, key: str) -> str:
    r = requests.post(
        "https://api.deepgram.com/v1/listen?model=nova-3&smart_format=true",
        headers={"Authorization": f"Token {key}", "Content-Type": "audio/wav"},
        data=wav.read_bytes(), timeout=60)
    r.raise_for_status()
    return r.json()["results"]["channels"][0]["alternatives"][0]["transcript"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()
    key = resolve_key("DEEPGRAM_API_KEY")
    if not key:
        print("missing DEEPGRAM_API_KEY")
        return 1

    fails = []
    for d in sorted((ROOT / "dataset" / "tasks").glob("s??-r0")):
        script = (d / "script.txt").read_text().strip() if (d / "script.txt").exists() else ""
        if not script:
            continue
        tr = transcript_of(d / "clip.wav", key)
        keys = [w.strip(".,?") for w in script.lower().split() if len(w) > 4 and w.isalpha()]
        missing = [w for w in set(keys) if w not in tr.lower()]
        status = "OK" if not missing else f"UNINTELLIGIBLE: {missing}"
        if missing:
            fails.append((d.name, missing, tr))
        print(f"{d.name}: {status}  ({tr[:60]!r})")
    if fails:
        print(f"\n{len(fails)} masters fail intelligibility — re-render or re-voice")
        return 1 if args.strict else 0
    print("\nall masters intelligible to reference STT")
    return 0


if __name__ == "__main__":
    sys.exit(main())
