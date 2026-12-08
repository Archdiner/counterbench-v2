"""CounterBench v2 — spine builder: 10 anchor scripts x clean master audio.

  python3 scenarios/spine.py          # build dataset/spine/sNN-r0/

Renders each script with macOS `say` (rotating voices), stamps
speech_end_ms + 1.0s tail via validate.py, and writes the hand-locked
gold. Degradation into R1-R4 is a separate build step (regimes render
FROM these masters, never re-recorded).
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from validate import stamp_and_pad  # noqa: E402

# voice rotation — one provider (tts:macos-say), multiple voices so no
# model overfits a single synthetic throat.
VOICES = ["Samantha", "Daniel", "Fred", "Kathy", "Reed (English (US))"]

# Each spine entry: id, script text, menu, initial cart, gold state, gold
# flags, primary tag, subtype. Gold is LOCKED — change = same discipline
# as GRADING.md.
def L(sku, qty, mods=None):
    return {"sku_id": sku, "qty": qty, "mods": sorted(mods or [])}


SPINE = [
    dict(n=1, voice=0, menu="smpl", tags=["clean-base"], subtype="single",
         text="Hi, can I get a double smash burger and a fries please.",
         initial=[], gold=[L("double_smash", 1), L("fries", 1)], flags=[]),

    dict(n=2, voice=1, menu="smpl", tags=["mod-binding"], subtype="coref",
         text="Can I get two double smashes. One with just cheese, and the other one with everything.",
         initial=[], gold=[L("double_smash", 1, ["just_cheese"]),
                           L("double_smash", 1, ["everything"])], flags=[]),

    dict(n=3, voice=2, menu="qahwah", tags=["mod-binding"], subtype="synonym",
         text="Can I get a medium iced matcha latte, light on the ice.",
         initial=[], gold=[L("matcha_latte", 1, ["iced", "less_ice", "medium"])], flags=[]),

    dict(n=4, voice=3, menu="smpl", tags=["rollback"], subtype="",
         text="I'll have a triple smash burger. Actually, you know what, make that a double.",
         initial=[], gold=[L("double_smash", 1)], flags=[]),

    dict(n=5, voice=4, menu="smpl", tags=["stateful-edit"], subtype="update",
         text="Actually, can you make the burger just cheese.",
         initial=[L("double_smash", 1), L("fries", 1)],
         gold=[L("double_smash", 1, ["just_cheese"]), L("fries", 1)], flags=[]),

    dict(n=6, voice=0, menu="smpl", tags=["stateful-edit"], subtype="remove",
         text="You know what, drop the fries.",
         initial=[L("double_smash", 1), L("fries", 2)],
         gold=[L("double_smash", 1)], flags=[]),

    dict(n=7, voice=1, menu="smpl", tags=["offmenu"], subtype="",
         text="Can I get a double smash and a chocolate milkshake.",
         initial=[], gold=[L("double_smash", 1)], flags=["unavailable:chocolate milkshake"]),  # item-phrase-as-spoken

    dict(n=8, voice=2, menu="qahwah", tags=["clarify-required"], subtype="missing-slot",
         text="Can I get a matcha latte with oat milk.",
         initial=[], gold=[], flags=["clarification:size"]),

    # voice=Samantha: Kathy/Daniel/Fred render "matcha" unintelligibly (STT-verified)
    dict(n=9, voice=0, menu="qahwah", tags=["clarify-required"], subtype="alias-ambig",
         text="Hi, can I get a matcha please.",
         initial=[], gold=[], flags=["clarification:item+size"]),  # size required for ALL matchas: minimal unblock is item+size

    dict(n=10, voice=4, menu="smpl", tags=["negative-control"], subtype="question",
         text="Hey, what comes on the double smash burger?",
         initial=[], gold=[], flags=[]),
]


def build() -> None:
    out_root = ROOT / "dataset" / "tasks"
    out_root.mkdir(exist_ok=True)
    for s in SPINE:
        tid = f"s{s['n']:02d}-r0"
        d = out_root / tid
        d.mkdir(exist_ok=True)
        audio = d / "clip.wav"
        voice = VOICES[s["voice"]]
        if not audio.exists():
            subprocess.run(
                ["say", "-v", voice, "-o", str(audio),
                 "--data-format=LEI16@16000", s["text"]], check=True)
        (d / "script.txt").write_text(s["text"] + "\n")  # diagnostic only, never fed to models
        (d / "task.json").write_text(json.dumps({
            "task_id": tid,
            "audio_path": "clip.wav",
            "menu_id": s["menu"],
            "initial_state": s["initial"],
            "expected_state": s["gold"],
            "expected_flags": s["flags"],
            "metadata": {
                "acoustic_category": "r0-clean",
                "snr_db": None,
                "speaker_count": 1,
                "speech_end_ms": 0,  # stamped below
                "event_tags": s["tags"],
                "subtype": s["subtype"],
                "audio_origin": "fixture",  # calibration-only; never pooled
            },
        }, indent=2) + "\n")
        end = stamp_and_pad(d)
        print(f"{tid}: speech_end={end}ms voice={voice}")


if __name__ == "__main__":
    build()
