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
    # id, name, gender, age, accent, accent_group, source — stratified design, see dataset/VOICES.md
    ("EXAVITQu4vr4xnSDxMaL", "Sarah",   "female",  "young",       "american",   "north_american", "premade"),
    ("cgSgspJ2msm6clMCkdW9", "Jessica", "female",  "young",       "american",   "north_american", "premade"),
    ("XrExE9yKIg1WjnnlVkGX", "Matilda", "female",  "middle_aged", "american",   "north_american", "premade"),
    ("CwhRBWXzGAHq8TQ4Fs17", "Roger",   "male",    "middle_aged", "american",   "north_american", "premade"),
    ("pqHfZKP75CvOlQylNhV4", "Bill",    "male",    "old",         "american",   "north_american", "premade"),
    ("Xb7hH8MSUJpSbSDYk0k2", "Alice",   "female",  "middle_aged", "british",    "british",        "premade"),
    ("JBFqnCBsd6RMkjVDRZzb", "George",  "male",    "middle_aged", "british",    "british",        "premade"),
    ("IKne3meq5aSn9XLyUdCD", "Charlie", "male",    "young",       "australian", "australian",     "premade"),
    ("cAH4YVTUer5jdQZqS1Pr", "Priya",   "female",  "young",       "indian",     "south_asian",    "library"),
    ("1htfrMbB2wb5mE8rbDPD", "Samar",   "male",    "young",       "indian",     "south_asian",    "library"),
    ("dYonefphxHWdJCPapWN0", "Suri",    "male",    "young",       "madurai",    "south_asian",    "library"),
    ("zqEzHqKqiKG27dHcL6ja", "Lumi",    "female",  "young",       "seoul",      "east_asian",     "library"),
    ("Tj0qZXxb7mncl9FbsePr", "Jin",     "male",    "young",       "seoul",      "east_asian",     "library"),
    ("u6a6bRv82Zfi9NzoIqvt", "Lia",     "female",  "middle_aged", "japanese",   "east_asian",     "library"),
    ("N3lb9fBo3sOSOXWYeC8i", "Sota",    "male",    "middle_aged", "kanto",      "east_asian",     "library"),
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
    """Settings jitter ONLY — voice identity is assigned by balanced_assignment(),
    not here. Jitter derives from script_id alone, independent of voice, so
    stability/speed are orthogonal to every voice stratum by construction."""
    j = rng_for(script_id, str(seed), "jitter")
    stability = 0.35 + (j % 1000) / 1000 * 0.30       # 0.35..0.65 uniform
    speed = 0.92 + ((j >> 12) % 1000) / 1000 * 0.20   # 0.92..1.12 uniform
    return 0, {"stability": round(stability, 3), "similarity_boost": 0.75,
               "speed": round(speed, 3)}


def balanced_assignment(scripts: list[dict], seed: int) -> dict[str, int]:
    """Exact orthogonal voice assignment — voice is a controlled variable.

    Design invariants (auditable in dataset/masters/voice_assignments.json):
      1. each voice appears EXACTLY twice per regime (15 voices x 2 = 30 clips)
         and exactly 10x across the corpus — voice x regime is perfectly balanced
      2. within a regime, assignment is a seeded permutation of the voice cycle,
         so voice is orthogonal to script position, menu, and event tag
      3. different permutation seed per regime — no positional aliasing
    """
    import random
    assign = {}
    regimes = sorted({s["regime"] for s in scripts})
    for rg in regimes:
        rs = sorted([s for s in scripts if s["regime"] == rg], key=lambda x: x["id"])
        cycle = list(range(len(VOICE_POOL))) * (len(rs) // len(VOICE_POOL))
        rem = len(rs) % len(VOICE_POOL)
        if rem:
            cycle += list(range(rem))
        rng = random.Random(rng_for("assign", rg, str(seed)))
        rng.shuffle(cycle)
        for s, vidx in zip(rs, cycle):
            assign[s["id"]] = vidx
    return assign


def to_wav(mp3_bytes: bytes, out: Path) -> None:
    tmp = out.with_suffix(".mp3")
    tmp.write_bytes(mp3_bytes)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp),
                    "-ar", "16000", "-ac", "1", "-sample_fmt", "s16", str(out)],
                   check=True)
    tmp.unlink()


# STT normalizes casual contractions even on perfect pronunciation —
# "lemme" arrives as "let me". Treating that as failure would burn credits
# re-rendering correct audio. Aliases are one-way: script word -> accepted forms.
STT_ALIASES = {
    "lemme": ["lemme", "let me"],
    "gonna": ["gonna", "going to"],
    "wanna": ["wanna", "want to"],
    "gimme": ["gimme", "give me"],
}


def keyword_present(word: str, transcript: str) -> bool:
    return any(form in transcript for form in STT_ALIASES.get(word, [word]))


def keywords_of(utterance: str) -> list[str]:
    words = [w.strip(".,?!").lower() for w in utterance.split()]
    return sorted({w for w in words if len(w) > 4 and w.isalpha() and w not in FILLERS})


def verify_clip(wav: Path, utterance: str, dg_key: str) -> tuple[bool, list[str], str, bool]:
    """Two-tier deepgram intelligibility check.

    Tier 1 plain transcript: all content keywords must appear.
    Tier 2 keyterm rescue: menu words like 'adeni' are out-of-vocabulary —
    plain STT hears 'adini' even on PERFECT pronunciation (verified on f011).
    If missing words are rescued by keyterm boost, the audio is intelligible
    and the failure was STT vocabulary, not TTS quality. Returns
    (ok, missing, transcript, keyterm_rescued)."""
    def listen(extra: str) -> str:
        r = requests.post(
            "https://api.deepgram.com/v1/listen?model=nova-3&smart_format=true" + extra,
            headers={"Authorization": f"Token {dg_key}", "Content-Type": "audio/wav"},
            data=wav.read_bytes(), timeout=60)
        r.raise_for_status()
        return r.json()["results"]["channels"][0]["alternatives"][0]["transcript"].lower()

    tr = listen("")
    missing = [w for w in keywords_of(utterance) if not keyword_present(w, tr)]
    if not missing:
        return True, [], tr, False
    boost = "".join("&keyterm=" + requests.utils.quote(w) for w in missing)
    tr2 = listen(boost)
    still = [w for w in missing if not keyword_present(w, tr2)]
    if not still:
        return True, [], tr2, True
    return False, still, tr, False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", choices=list(PROVIDERS), default="elevenlabs")
    ap.add_argument("--model", default="eleven_v4_turbo",
                    choices=["eleven_v4_turbo", "eleven_v4"])  # never flash
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--scripts", default="fill_scripts.json",
                    help="scripts json inside dataset/ (hard split: hard_scripts.json)")
    ap.add_argument("--only", default="", help="comma list of script ids to render")
    args = ap.parse_args()

    scripts = json.loads((ROOT / "dataset" / args.scripts).read_text())["scripts"]
    if args.only:
        keep = set(args.only.split(","))
        scripts = [s for s in scripts if s["id"] in keep]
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
    full_corpus = json.loads((ROOT / "dataset" / args.scripts).read_text())["scripts"]
    assign = balanced_assignment(full_corpus, args.seed)
    manifest_rows: list[dict] = []
    import threading
    lock = threading.Lock()

    def render_one(s) -> None:
        fid, regime = s["id"], s["regime"]
        final_dir = tasks_root / f"{fid}-{regime}"
        if (final_dir / "task.json").exists() and (final_dir / "clip.wav").exists():
            with lock:
                stats["skipped"] += 1
            return

        mdir = masters / fid
        mdir.mkdir(exist_ok=True)
        wav = mdir / "clip.wav"

        ok = False
        attemptlog: list[dict] = []
        final_settings = None
        final_rescued = False
        assigned = assign[fid]
        for attempt in range(3):
            _, settings = voice_assignment(fid, args.seed)
            # NOTE: eleven_v4_turbo SILENTLY IGNORES voice_settings.speed
            # (verified: identical durations at 0.7 vs 1.3). The speed value
            # in metadata is nominal-only on turbo. Duration control for
            # long_horizon happens post-hoc via atempo below.
            if attempt == 0:
                vidx = assigned
            elif attempt == 1:
                vidx = assigned
                settings["stability"] = min(settings["stability"] + 0.15, 0.8)
            else:
                # stratum-preserving fallback: next voice in the SAME accent group,
                # so retries never silently skew the accent distribution
                group = VOICE_POOL[assigned][5]
                mates = [i2 for i2, v in enumerate(VOICE_POOL) if v[5] == group and i2 != assigned]
                vidx = mates[0] if mates else (assigned + 1) % len(VOICE_POOL)
            vid, vname, gender, age, accent, agroup, vsource = VOICE_POOL[vidx]
            if attempt:
                with lock:
                    stats["retries"] += 1
            try:
                if attempt or not wav.exists():
                    mp3 = PROVIDERS[args.provider](s["utterance"], vid, settings, args.model, key)
                    with lock:
                        stats["chars"] += len(s["utterance"])
                    to_wav(mp3, wav)
                if s.get("capability") == "long_horizon":
                    # turbo ignores speed; stretch at the wav layer instead.
                    # target 28s nominal — inside 25-40s with margin for
                    # script-length variance across the 12 clips
                    import wave as _wv
                    with _wv.open(str(wav), "rb") as _w:
                        dur = _w.getnframes() / _w.getframerate()
                    if dur < 27.0:
                        factor = round(dur / 28.0, 3)  # <1.0 = slower/longer
                        stretched = wav.with_suffix(". stretched.tmp.wav".replace(" ", ""))
                        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav),
                                        "-af", f"atempo={factor}", "-ar", "16000", "-ac", "1",
                                        "-sample_fmt", "s16", str(stretched)], check=True)
                        stretched.replace(wav)
                        settings["atempo"] = factor
                good, missing, transcript, rescued = verify_clip(wav, s["utterance"], dg_key)
                attemptlog.append({"attempt": attempt, "voice": vname, "missing": missing,
                                   "rescued": rescued, "transcript": transcript[:120]})
                if good:
                    ok = True
                    final_settings = dict(settings)
                    final_rescued = rescued
                    break
            except Exception as e:
                attemptlog.append({"attempt": attempt, "voice": vname, "error": str(e)[:160]})
            time.sleep(0.5)
        if not ok:
            with lock:
                stats["failed"] += 1
                with failures_log.open("a") as f:
                    f.write(json.dumps({"id": fid, "utterance": s["utterance"], "attempts": attemptlog}) + "\n")
            print(f"{fid}: VERIFY FAILED x3 — logged, skipped")
            return

        # master task.json (id fXXX-r0 so degrade strips correctly)
        # voice identity/strata are the FINAL rendering voice (post-retry),
        # tagged in full so downstream analysis can stratify by every quality
        settings = final_settings
        meta = {
            "event_tags": [s["event_tag"]], "subtype": s["subtype"] or "",
            "speaker_count": 1, "audio_origin": f"tts:{args.provider}",
            "tts_provider": args.provider, "tts_model": args.model,
            "voice_id": vid, "voice_name": vname, "voice_gender": gender,
            "voice_age": age, "accent": accent, "accent_group": agroup,
            "voice_source": vsource, "voice_pool": "v2-stratified-15",
            "voice_assigned": VOICE_POOL[assigned][1],
            "voice_fallback": vname != VOICE_POOL[assigned][1],
            "verify_attempts": len(attemptlog),
            "verify_keyterm_rescued": final_rescued,
            "voice_settings": settings, "speech_end_ms": 0,
            "capabilities": [s["capability"]] if s.get("capability") else [],
            "compound": False,
            "split": s.get("split", ""),
        }
        task = {
            "task_id": f"{fid}-r0", "audio_path": "clip.wav", "menu_id": s["menu"],
            "initial_state": s["initial_state"], "expected_state": s["expected_state"],
            "expected_flags": s["expected_flags"], "acceptable_phrases": {},
            "metadata": meta,
        }
        (mdir / "task.json").write_text(json.dumps(task, indent=2) + "\n")
        (mdir / "script.txt").write_text(s["utterance"] + "\n")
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
        with lock:
            stats["rendered"] += 1
            manifest_rows.append({
                "id": fid, "regime": regime, "menu": s["menu"], "event_tag": s["event_tag"],
                "voice": vname, "gender": gender, "age": age, "accent": accent,
                "accent_group": agroup, "source": vsource, "fallback": vname != VOICE_POOL[assigned][1],
                "verify_attempts": len(attemptlog), "keyterm_rescued": final_rescued,
                "stability": settings["stability"], "speed": settings["speed"]})
        print(f"{fid}-{regime}: ok ({vname}, {accent})")

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(render_one, scripts))

    if manifest_rows:
        pool_hash = hashlib.sha256(json.dumps(VOICE_POOL).encode()).hexdigest()[:10]
        prior_rows = []
        va_path = masters / "voice_assignments.json"
        if va_path.exists():
            try:
                prior_rows = json.loads(va_path.read_text()).get("assignments", [])
            except Exception:
                prior_rows = []
        seen = {r["id"] for r in manifest_rows}
        merged = [r for r in prior_rows if r.get("id") not in seen] + manifest_rows
        manifest_rows = merged
        (masters / "voice_assignments.json").write_text(json.dumps({
            "pool_version": "v2-stratified-15", "pool_sha": pool_hash,
            "design": "each voice exactly 2x per regime; seeded permutation per regime; "
                      "settings jitter orthogonal to voice; stratum-preserving fallback",
            "assignments": manifest_rows}, indent=1) + "\n")
    print(f"\nrendered {stats['rendered']}, skipped {stats['skipped']}, "
          f"failed {stats['failed']}, retries {stats['retries']}, chars burned {stats['chars']}")
    return 0 if stats["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
