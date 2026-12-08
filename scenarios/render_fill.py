#!/usr/bin/env python3
"""CounterBench v2 — fill master renderer (TTS -> locked pipeline).

  python3 scenarios/render_fill.py --dry-run            # chars + credit estimate
  python3 scenarios/render_fill.py --limit 5            # smoke: one per regime
  python3 scenarios/render_fill.py                      # render everything missing

Provider interface is deliberately thin: a provider is a callable
(text, voice, settings, model) -> audio bytes (mp3). Adding a provider
(or human recordings dropped into dataset/masters/) never touches
existing tasks: rendering is resumable and skips valid masters on disk.

Pipeline per script (locked, same as spine):
  TTS -> ffmpeg to 16kHz mono s16 wav -> task.json/script.txt ->
  validate.stamp_and_pad (VAD speech_end + 1.0s tail) ->
  verify intelligibility (deepgram keyword check, 2 retries) ->
  degrade.render for r1..r4 / direct copy for r0.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from adapters.keys import resolve_key  # noqa: E402

# Voice pool: queried from GET /v1/voices on 2026-12 (premade, diverse).
# id, name, gender, age, accent — assignment is deterministic by seed.
VOICE_POOL = [
    ("EXAVITQu4vr4xnSDxMaL", "Sarah",   "female",  "young",       "american"),
    ("FGY2WhTYpPnrIDTdsKH5", "Laura",   "female",  "young",       "american"),
    ("cgSgspJ2msm6clMCkdW9", "Jessica", "female",  "young",       "american"),
    ("XrExE9yKIg1WjnnlVkGX", "Matilda", "female",  "middle_aged", "american"),
    ("Xb7hH8MSUJpSbSDYk0k2", "Alice",   "female",  "middle_aged", "british"),
    ("pFZP5JQG7iQjIQuC4Bku", "Lily",    "female",  "middle_aged", "british"),
    ("CwhRBWXzGAHq8TQ4Fs17", "Roger",   "male",    "middle_aged", "american"),
    ("IKne3meq5aSn9XLyUdCD", "Charlie", "male",    "young",       "australian"),
    ("JBFqnCBsd6RMkjVDRZzb", "George",  "male",    "middle_aged", "british"),
    ("bIHbv24MWmeRgasZH58o", "Will",    "male",    "young",       "american"),
    ("pqHfZKP75CvOlQylNhV4", "Bill",    "male",    "old",         "american"),
    ("SAz9YHcvj6GT2YYXdXww", "River",   "neutral", "middle_aged", "american"),
]

FILLERS = {"um", "uh", "umm", "uhh", "er", "hmm", "hey", "sorry", "please", "thanks"}


# ---------- providers ----------

def elevenlabs_tts(text: str, voice_id: str, settings: dict, model: str, key: str) -> bytes:
    r = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
        headers={"xi-api-key": key, "Content-Type": "application/json"},
        params={"output_format": "mp3_44100_128"},
        json={"text": text, "model_id": model, "voice_settings": settings},
        timeout=120)
    if r.status_code != 200:
        raise RuntimeError(f"elevenlabs {r.status_code}: {r.text[:200]}")
    return r.content


PROVIDERS = {"elevenlabs": elevenlabs_tts}


# ---------- helpers ----------

def rng_for(*parts: str) -> int:
    return int.from_bytes(hashlib.sha256("|".join(parts).encode()).digest()[:4], "big")


def voice_assignment(script_id: str, seed: int) -> tuple[int, dict]:
    """Deterministic voice + per-clip settings jitter."""
    base = rng_for(script_id, str(seed))
    vidx = base % len(VOICE_POOL)
    j = rng_for(script_id, str(seed), "jitter")
    stability = 0.35 + (j % 1000) / 1000 * 0.30       # 0.35..0.65
    speed = 0.92 + ((j >> 12) % 1000) / 1000 * 0.20   # 0.92..1.12
    return vidx, {"stability": round(stability, 3), "similarity_boost": 0.75,
                  "speed": round(speed, 3)}


def to_wav(mp3_bytes: bytes, out: Path) -> None:
    tmp = out.with_suffix(".mp3")
    tmp.write_bytes(mp3_bytes)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp),
                    "-ar", "16000", "-ac", "1", "-sample_fmt", "s16", str(out)],
                   check=True)
    tmp.unlink()


def keywords_of(utterance: str) -> list[str]:
    words = [w.strip(".,?!").lower() for w in utterance.split()]
    return sorted({w for w in words if len(w) > 4 and w.isalpha() and w not in FILLERS})


def verify_clip(wav: Path, utterance: str, dg_key: str) -> tuple[bool, list[str], str]:
    """Deepgram keyword intelligibility check — same logic as verify_masters."""
    r = requests.post(
        "https://api.deepgram.com/v1/listen?model=nova-3&smart_format=true",
        headers={"Authorization": f"Token {dg_key}", "Content-Type": "audio/wav"},
        data=wav.read_bytes(), timeout=60)
    r.raise_for_status()
    tr = r.json()["results"]["channels"][0]["alternatives"][0]["transcript"].lower()
    missing = [w for w in keywords_of(utterance) if w not in tr]
    return not missing, missing, tr


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", choices=list(PROVIDERS), default="elevenlabs")
    ap.add_argument("--model", default="eleven_v4_turbo",
                    choices=["eleven_v4_turbo", "eleven_v4"])  # never flash
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    scripts = json.loads((ROOT / "dataset" / "fill_scripts.json").read_text())["scripts"]
    if args.limit:
        # round-robin across regimes so --limit 5 covers r0..r4
        by_regime: dict[str, list] = {}
        for s in scripts:
            by_regime.setdefault(s["regime"], []).append(s)
        picked, i = [], 0
        while len(picked) < args.limit:
            added = False
            for rg in sorted(by_regime):
                if i < len(by_regime[rg]) and len(picked) < args.limit:
                    picked.append(by_regime[rg][i]); added = True
            if not added:
                break
            i += 1
        scripts = picked

    if args.dry_run:
        total = sum(len(s["utterance"]) for s in scripts)
        print(f"{len(scripts)} scripts, {total} chars")
        print(f"estimated credits ~{total} (1 char = 1 credit, turbo); "
              f"account balance check recommended before full run")
        return 0

    key = resolve_key("ELEVENLABS_API_KEY")
    dg_key = resolve_key("DEEPGRAM_API_KEY")
    if not key or not dg_key:
        print("missing ELEVENLABS_API_KEY or DEEPGRAM_API_KEY")
        return 1

    from validate import stamp_and_pad
    import degrade as deg

    masters = ROOT / "dataset" / "masters"
    tasks_root = ROOT / "dataset" / "tasks"
    failures_log = masters / "verify_failures.jsonl"
    masters.mkdir(exist_ok=True)

    stats = {"rendered": 0, "skipped": 0, "failed": 0, "retries": 0, "chars": 0}
    for s in scripts:
        fid, regime = s["id"], s["regime"]
        final_dir = tasks_root / f"{fid}-{regime}"
        if (final_dir / "task.json").exists() and (final_dir / "clip.wav").exists():
            stats["skipped"] += 1
            continue

        mdir = masters / fid
        mdir.mkdir(exist_ok=True)
        wav = mdir / "clip.wav"

        ok = False
        attemptlog = []
        for attempt in range(3):
            vidx, settings = voice_assignment(fid, args.seed + attempt)
            vid, vname, gender, age, accent = VOICE_POOL[vidx]
            if attempt == 1:
                settings["stability"] = min(settings["stability"] + 0.15, 0.8)
            if attempt:
                stats["retries"] += 1
            try:
                if attempt or not wav.exists():
                    mp3 = PROVIDERS[args.provider](s["utterance"], vid, settings, args.model, key)
                    stats["chars"] += len(s["utterance"])
                    to_wav(mp3, wav)
                good, missing, transcript = verify_clip(wav, s["utterance"], dg_key)
                attemptlog.append({"attempt": attempt, "voice": vname, "missing": missing,
                                   "transcript": transcript[:120]})
                if good:
                    ok = True
                    break
            except Exception as e:
                attemptlog.append({"attempt": attempt, "voice": vname, "error": str(e)[:160]})
            time.sleep(0.5)
        if not ok:
            stats["failed"] += 1
            with failures_log.open("a") as f:
                f.write(json.dumps({"id": fid, "utterance": s["utterance"], "attempts": attemptlog}) + "\n")
            print(f"{fid}: VERIFY FAILED x3 — logged, skipped")
            continue

        # master task.json (id fXXX-r0 so degrade strips correctly)
        _, settings = voice_assignment(fid, args.seed)
        vid, vname, gender, age, accent = VOICE_POOL[rng_for(fid, str(args.seed)) % len(VOICE_POOL)]
        meta = {
            "event_tags": [s["event_tag"]], "subtype": s["subtype"],
            "speaker_count": 1, "audio_origin": f"tts:{args.provider}",
            "tts_provider": args.provider, "tts_model": args.model,
            "voice_id": vid, "voice_name": vname, "accent": accent,
            "voice_settings": settings, "speech_end_ms": 0,
        }
        task = {
            "task_id": f"{fid}-r0", "audio_path": "clip.wav", "menu_id": s["menu"],
            "initial_state": s["initial_state"], "expected_state": s["expected_state"],
            "expected_flags": s["expected_flags"], "acceptable_phrases": {},
            "metadata": meta,
        }
        (mdir / "task.json").write_text(json.dumps(task, indent=2) + "\n")
        (mdir / "script.txt").write_text(s["utterance"] + "\n")
        # copy the verified wav into the master dir layout if retries rewrote it
        stamp_and_pad(mdir)

        if regime == "r0":
            final_dir.mkdir(parents=True, exist_ok=True)
            import shutil
            shutil.copy(mdir / "clip.wav", final_dir / "clip.wav")
            shutil.copy(mdir / "script.txt", final_dir / "script.txt")
            final_task = json.loads((mdir / "task.json").read_text())
            final_task["metadata"]["acoustic_category"] = "clean"
            (final_dir / "task.json").write_text(json.dumps(final_task, indent=2) + "\n")
        else:
            deg.render(mdir, regime, tasks_root)
        stats["rendered"] += 1
        print(f"{fid}-{regime}: ok ({vname}, {accent})")

    print(f"\nrendered {stats['rendered']}, skipped {stats['skipped']}, "
          f"failed {stats['failed']}, retries {stats['retries']}, chars burned {stats['chars']}")
    return 0 if stats["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
