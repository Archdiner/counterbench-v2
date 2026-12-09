"""CounterBench v2 — dataset invariant validator + audio stamper.

Usage:
  python3 validate.py dataset/           check every fixture (CI-safe)
  python3 validate.py --stamp task_dir/  compute speech_end_ms (stdlib
                                         energy VAD) + pad a uniform
                                         1.0s tail into audio.wav

Invariants enforced on every task fixture:
  1. task.json parses against the strict schema
  2. audio exists, is WAV, 16 kHz, mono, 16-bit PCM
  3. metadata.speech_end_ms is set and inside the audio duration
  4. audio duration >= speech_end_ms + ~1.0s uniform tail (±80 ms)
  5. menu_id exists under dataset/menus/
  6. every sku in initial/expected state is a real menu id
  7. expected_flags use the "clarification:"/"unavailable:" format
"""
from __future__ import annotations

import json
import math
import struct
import sys
import wave
from pathlib import Path

from schemas import Menu, TaskFixture, load_menu

RATE = 16000
TAIL_MS = 1000
TAIL_TOL_MS = 80


class InvariantError(Exception):
    pass


# ---------- audio helpers ----------

def _read_wav(path: Path) -> tuple[int, int, int, list[int], float]:
    """Return (rate, channels, sampwidth, samples, duration_ms)."""
    try:
        with wave.open(str(path), "rb") as w:
            rate, ch, sw, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
            raw = w.readframes(n)
    except wave.Error as e:
        raise InvariantError(f"{path.name}: not a readable WAV ({e})")
    if sw != 2:
        raise InvariantError(f"{path.name}: sampwidth {sw}B, expected 16-bit PCM")
    samples = list(struct.unpack(f"<{n * ch}h", raw))
    return rate, ch, sw, samples, n / rate * 1000


def speech_end_ms(path: Path, frame_ms: int = 20, floor_pct: float = 0.10,
                  hold_ms: int = 160) -> int:
    """Stdlib energy VAD: last frame whose RMS exceeds the floor
    (floor = floor_pct of the loudest frame), with a small hold-back."""
    rate, ch, _, samples, dur = _read_wav(path)
    if rate != RATE or ch != 1:
        raise InvariantError(f"{path.name}: needs {RATE}Hz mono for VAD")
    fpf = rate * frame_ms // 1000
    frames = [samples[i:i + fpf] for i in range(0, len(samples), fpf)]
    rms = [math.sqrt(sum(s * s for s in f) / max(len(f), 1)) for f in frames]
    peak = max(rms) or 1.0
    voiced = [i for i, r in enumerate(rms) if r > peak * floor_pct]
    last = (voiced[-1] + 1) * frame_ms if voiced else 0
    return min(int(last + hold_ms), int(dur))


def stamp_and_pad(task_dir: Path) -> int:
    """Compute speech_end_ms for audio.wav, write back task.json, and pad
    the clip to speech_end + 1.0s of deterministic low-level room tone."""
    task_path = task_dir / "task.json"
    task = TaskFixture.model_validate(json.loads(task_path.read_text()))
    audio = task_dir / task.audio_path
    end = speech_end_ms(audio)
    rate, ch, sw, samples, dur = _read_wav(audio)

    pad_ms = end + TAIL_MS - int(dur)
    if pad_ms > 0:
        # deterministic pseudo-noise at -46 dBFS (room tone)
        n_pad = rate * pad_ms // 1000
        noise = [(1103 * (i % 37) % 97 - 48) * 6 for i in range(n_pad)]
        samples += noise
        with wave.open(str(audio), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    task.metadata.speech_end_ms = end
    task_path.write_text(task.model_dump_json(indent=2) + "\n")
    return end


# ---------- invariants ----------

def check_task(task_dir: Path, menus: dict[str, Menu]) -> list[str]:
    errs: list[str] = []
    tp = task_dir / "task.json"
    if not tp.exists():
        return [f"{task_dir.name}: no task.json"]
    try:
        task = TaskFixture.model_validate(json.loads(tp.read_text()))
    except Exception as e:
        return [f"{task_dir.name}: schema invalid — {e}"]

    audio = task_dir / task.audio_path
    if not audio.exists():
        # r1-r4 mixed clips are license-gated out of the repo; a recipe-only
        # checkout regenerates them with pull_beds.py + degrade.py. Missing
        # audio is reported separately from invariant violations.
        errs.append(f"{task.task_id}: audio not rendered locally ({task.audio_path})|AUDIO_MISSING")
    else:
        try:
            rate, ch, sw, _, dur = _read_wav(audio)
            if rate != RATE:
                errs.append(f"{task.task_id}: {rate}Hz, expected {RATE}Hz")
            if ch != 1:
                errs.append(f"{task.task_id}: {ch} channels, expected mono")
            end = task.metadata.speech_end_ms
            if end > dur:
                errs.append(f"{task.task_id}: speech_end_ms {end} > duration {dur:.0f}")
            tail = dur - end
            if not (TAIL_MS - TAIL_TOL_MS <= tail <= TAIL_MS + TAIL_TOL_MS):
                errs.append(f"{task.task_id}: trailing tail {tail:.0f}ms, expected ~{TAIL_MS}ms")
        except InvariantError as e:
            errs.append(str(e))

    menu = menus.get(task.menu_id)
    if menu is None:
        errs.append(f"{task.task_id}: menu_id {task.menu_id!r} not in dataset/menus/")
    else:
        ids = {it.id for it in menu.items}
        for ln in task.initial_state + task.expected_state:
            if ln.sku_id not in ids:
                errs.append(f"{task.task_id}: {ln.sku_id!r} not a {task.menu_id} sku")

    from schemas import CLARIFY_SLOTS
    for f in task.expected_flags:
        if f.startswith("clarification:"):
            slots = f.split(":", 1)[1].split("+")
            bad = [s for s in slots if s not in CLARIFY_SLOTS]
            if bad:
                errs.append(f"{task.task_id}: clarify slots {bad} not in {sorted(CLARIFY_SLOTS)}")
        elif not f.startswith("unavailable:"):
            errs.append(f"{task.task_id}: malformed expected_flag {f!r}")

    from schemas import PRIMARY_TAGS
    primaries = [t for t in task.metadata.event_tags if t in PRIMARY_TAGS]
    if len(primaries) != 1:
        errs.append(f"{task.task_id}: needs exactly one primary event tag "
                    f"(got {primaries or task.metadata.event_tags})")
    origin = task.metadata.audio_origin
    if not (origin in ("human_studio", "human_wild", "fixture") or origin.startswith("tts:")):
        errs.append(f"{task.task_id}: audio_origin {origin!r} must be human_studio|human_wild|fixture|tts:<provider>")
    if task.metadata.event_tags and "stateful-edit" in task.metadata.event_tags and not task.initial_state:
        errs.append(f"{task.task_id}: stateful-edit tag but initial_state is empty")

    from schemas import CAPABILITIES
    caps = task.metadata.capabilities
    bad = [c for c in caps if c not in CAPABILITIES]
    if bad:
        errs.append(f"{task.task_id}: capabilities {bad} not in {sorted(CAPABILITIES)}")
    if len(caps) != len(set(caps)):
        errs.append(f"{task.task_id}: duplicate capabilities {caps}")
    if not task.metadata.compound and len(caps) > 1:
        errs.append(f"{task.task_id}: compound=false but {len(caps)} capabilities — "
                    f"isolated tasks carry exactly one")
    if caps and task.metadata.compound and len(caps) < 2:
        errs.append(f"{task.task_id}: compound=true needs 2+ capabilities")
    return errs


def validate(dataset_dir: Path) -> int:
    menus = {p.stem: load_menu(p) for p in (dataset_dir / "menus").glob("*.json")}
    if not menus:
        print("validate: no menus found")
        return 1
    errs: list[str] = []
    task_dirs = sorted(p for p in (dataset_dir / "tasks").iterdir() if p.is_dir())
    for d in task_dirs:
        errs += check_task(d, menus)
    missing = [e for e in errs if e.endswith("|AUDIO_MISSING")]
    hard = [e for e in errs if not e.endswith("|AUDIO_MISSING")]
    for e in hard:
        print(f"  FAIL {e}")
    if missing:
        print(f"  note: {len(missing)} mixed clip(s) not rendered locally; regenerate "
              f"with python3 scenarios/pull_beds.py then python3 degrade.py")
    if hard:
        print(f"{len(hard)} invariant violation(s) in {len(task_dirs)} tasks")
        return 1
    print(f"all structural invariants hold ({len(task_dirs)} tasks, {len(menus)} menus)")
    return 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "--stamp":
        end = stamp_and_pad(Path(args[1]))
        print(f"speech_end_ms={end}")
    else:
        sys.exit(validate(Path(args[0] if args else "dataset")))
