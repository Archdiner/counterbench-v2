"""CounterBench v2 — deterministic degradation renderer.

  python3 degrade.py                       # render all spine masters x R1..R4
  python3 degrade.py --task s03 --regime r2

Locked recipes (dataset/SCENARIOS.md):
  R0  clean master, untouched (>= 25 dB — the control arm; already built)
  R1  wham_pool scene at 8..12 dB SNR  (busy counter — distinct WHAM babble scene per clip)
  R2  demand_pcafeter at 0..5 dB SNR  (heavy floor — dense cafeteria walla,
      continuous across frames: 5dB p10-p90 spread vs dkitchen 10.6dB spiky)
      sink/fridge/dishes, not a commercial grill; harsh enough at this SNR,
      labeled accurately here and in LICENSES.md)
  R3  talker_pool clip at 0..6 dB SIR  (crosstalk — distinct v1-tape talker per clip)
  R4  drive-thru channel: 300-3400 Hz bandpass + 8 kHz codec roundtrip
      + mild clipping + small room reverb, over demand_presto premix at 8-12 dB

Determinism: every per-task draw (noise slice offset, exact SNR inside the
regime range, reverb IR) comes from a seeded RNG — same task+regime+seed
produces byte-identical WAV. SNR/SIR is anchored on the active speech
window [0, speech_end_ms] of the clean master, and every render verifies
the achieved ratio within ±1.5 dB of target or raises.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

SR = 16000
TOL_DB = 1.5

REGIME_META = {
    "r1": {"bed": "wham_pool", "range": (8.0, 12.0), "kind": "snr",
           "label": "r1-busy-counter"},
    "r2": {"bed": "demand_pcafeter", "range": (0.0, 5.0), "kind": "snr",
           "label": "r2-heavy-floor"},
    "r3": {"bed": "talker_pool", "range": (0.0, 6.0), "kind": "sir",
           "label": "r3-crosstalk"},
    "r4": {"bed": "demand_presto", "range": (8.0, 12.0), "kind": "channel",
           "label": "r4-degraded-channel"},
}


def resolve_bed(bed_key: str, rng: np.random.Generator) -> tuple[np.ndarray, str]:
    """Load the noise bed for a regime. 'wham_pool' picks ONE distinct scene
    per seed — 200 clips never loop the same 13-second bed. Long DEMAND beds
    use seeded windows downstream. Returns (samples, provenance_id)."""
    beds_dir = ROOT / "dataset" / "noise_beds"
    if bed_key.endswith("_pool"):
        ext = json.loads((beds_dir / "manifest.json").read_text())
        info = ext["beds"][bed_key]
        entries = info.get("scenes") or info.get("clips")
        pick = entries[int(rng.integers(0, len(entries)))]
        return load_wav(beds_dir / pick["file"]), pick["file"]
    return load_wav(beds_dir / f"{bed_key}.wav"), bed_key


def load_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        assert w.getframerate() == SR and w.getnchannels() == 1
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64)


def write_wav(path: Path, x: np.ndarray) -> None:
    xi = np.clip(np.round(x), -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(xi.tobytes())


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def bed_loop(bed: np.ndarray, n: int, offset: int) -> np.ndarray:
    """Deterministic slice of bed, looped to length n from offset.
    When the bed must wrap (long-horizon 30-45s masters), seams get a
    50ms equal-power overlap-add crossfade — a raw modulo wrap clicks
    like a tape splice under R2/R4."""
    rotated = np.concatenate([bed[offset:], bed[:offset]])
    if n <= len(rotated):
        return rotated[:n].copy()
    xfade = min(int(0.05 * SR), len(rotated) // 4)
    t = np.linspace(0, np.pi / 2, xfade)
    out = np.zeros(n)
    step = len(rotated) - xfade
    pos = 0
    while pos < n:
        take = min(len(rotated), n - pos)
        seg = rotated[:take]
        if pos == 0:
            out[:take] = seg
        else:
            k = min(xfade, take)
            out[pos:pos + k] = (out[pos:pos + k] * np.cos(t[:k]) ** 2
                                + seg[:k] * np.sin(t[:k]) ** 2)
            if take > k:
                out[pos + k:pos + take] = seg[k:]
        pos += step if take == len(rotated) else take
    return out


def mix_at_snr(sig: np.ndarray, bed: np.ndarray, end_ms: int, target_db: float,
               rng: np.random.Generator) -> tuple[np.ndarray, float]:
    """Mix bed under sig so active-window [0, end_ms] SNR/SIR == target.
    Returns (mixed, achieved_db). Noise spans the WHOLE clip incl. tail —
    the room does not go silent when the customer stops talking."""
    n = len(sig)
    offset = int(rng.integers(0, len(bed)))
    noise = bed_loop(bed, n, offset)
    w = int(end_ms * SR / 1000)
    p_sig = float(np.mean(sig[:w] ** 2)) or 1.0
    p_noise = float(np.mean(noise[:w] ** 2)) or 1.0
    gain = np.sqrt(p_sig / (p_noise * 10 ** (target_db / 10)))
    noise *= gain
    achieved = 10 * np.log10(p_sig / (float(np.mean(noise[:w] ** 2)) or 1e-12))
    mixed = sig + noise
    peak = np.max(np.abs(mixed))
    if peak > 32000:
        mixed *= 32000 / peak  # scales both — preserves ratio
    return mixed, achieved


def degrade_channel(sig: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """R4 drive-thru: bandpass -> reverb -> codec roundtrip -> mild clip."""
    from scipy import signal as ss
    # 300-3400 Hz bandpass (telephony band)
    b, a = ss.butter(4, [300 / (SR / 2), 3400 / (SR / 2)], btype="band")
    x = ss.filtfilt(b, a, sig)
    # small room reverb: deterministic exponential-decay IR, 12% wet
    irlen = int(0.08 * SR)
    ir = rng.standard_normal(irlen) * np.exp(-np.linspace(0, 6, irlen))
    ir /= np.max(np.abs(ir))
    wet = ss.fftconvolve(x, ir)[: len(x)]
    x = x + 0.12 * wet
    # codec-ish: 8 kHz roundtrip + 8-bit quantization crush
    x8 = ss.decimate(x, 2, zero_phase=True)
    x = ss.resample_poly(x8, 2, 1)[: len(x)]
    if len(x) < len(sig):
        x = np.pad(x, (0, len(sig) - len(x)))
    x = np.round(x / 256) * 256
    # mild clipping: push 1.4x into 85% full-scale
    x = np.clip(x * 1.4, -32768 * 0.85, 32767 * 0.85)
    peak = np.max(np.abs(x))
    if peak > 0:
        x = x / peak * 24000  # normalize hot but consistent
    return x


def render(master_dir: Path, regime: str, out_root: Path, seed: int = 0,
           force: bool = False) -> dict:
    task = json.loads((master_dir / "task.json").read_text())
    master_id = task["task_id"]          # e.g. s03-r0
    base = master_id.rsplit("-r0", 1)[0]  # s03
    tid = f"{base}-{regime}"
    sig = load_wav(master_dir / task["audio_path"])
    end_ms = task["metadata"]["speech_end_ms"]
    seed_int = int.from_bytes(
        hashlib.sha256(f"{master_id}|{regime}|{seed}".encode()).digest()[:4], "big")
    rng = np.random.default_rng(seed_int)

    meta = REGIME_META[regime]
    recipe = {"regime": regime, "master": master_id, "seed": seed}
    if meta["kind"] in ("snr", "sir"):
        bed, bed_prov = resolve_bed(meta["bed"], rng)
        lo, hi = meta["range"]
        target = round(float(rng.uniform(lo, hi)), 2)
        mixed, achieved = mix_at_snr(sig, bed, end_ms, target, rng)
        assert abs(achieved - target) <= TOL_DB, f"{tid}: achieved {achieved:.2f} vs target {target}"
        recipe.update({"bed": bed_prov, f"target_{meta['kind']}_db": target,
                       f"achieved_{meta['kind']}_db": round(achieved, 2)})
    else:
        # drive-thru is noise AND channel: mix the floor bed at 8-12 dB
        # FIRST (noise present at the mic), then the chain acts on both.
        bed, bed_prov = resolve_bed(meta["bed"], rng)
        lo, hi = meta["range"]
        target = round(float(rng.uniform(lo, hi)), 2)
        premixed, achieved = mix_at_snr(sig, bed, end_ms, target, rng)
        assert abs(achieved - target) <= TOL_DB, f"{tid}: premix {achieved:.2f} vs {target}"
        mixed = degrade_channel(premixed, rng)
        recipe.update({"bed": bed_prov, "premix_snr_db": target,
                       "achieved_premix_snr_db": round(achieved, 2),
                       "channel": "bandpass300-3400+reverb+codec8k+clip"})

    out = out_root / tid
    out.mkdir(parents=True, exist_ok=True)
    write_wav(out / "clip.wav", mixed)
    recipe["wav_sha256"] = sha256_bytes((out / "clip.wav").read_bytes())
    if master_dir.joinpath("script.txt").exists():
        (out / "script.txt").write_text(master_dir.joinpath("script.txt").read_text())

    task["task_id"] = tid
    task["metadata"]["acoustic_category"] = meta["label"]
    if meta["kind"] in ("snr", "sir"):
        task["metadata"]["snr_db"] = recipe[f"target_{meta['kind']}_db"]
    elif "premix_snr_db" in recipe:
        task["metadata"]["snr_db"] = recipe["premix_snr_db"]
    task["metadata"]["recipe"] = recipe
    # spine say-masters are calibration fixtures; fill masters carry their own
    # origin (tts:elevenlabs etc) — never clobber it
    task["metadata"]["audio_origin"] = task["metadata"].get("audio_origin") or "fixture"
    new_task = json.dumps(task, indent=2) + "\n"
    existing = out / "task.json"
    if existing.exists() and existing.read_text() != new_task and not force:
        raise RuntimeError(
            f"{tid}: refusing to overwrite existing task.json with differing "
            "content (frozen corpus artifact). The mixed clip.wav is "
            "regenerable, task.json is not — use scripts/render_corpus.py "
            "for verification renders, or pass force=True to override.")
    existing.write_text(new_task)
    return recipe


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", help="single spine id like s03 (default: all)")
    ap.add_argument("--regime", choices=["r1", "r2", "r3", "r4"])
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    tasks_root = ROOT / "dataset" / "tasks"
    masters = sorted(p for p in tasks_root.iterdir()
                     if p.is_dir() and p.name.startswith("s") and p.name.endswith("-r0"))
    if args.task:
        masters = [p for p in masters if p.name.startswith(args.task)]
    regimes = [args.regime] if args.regime else ["r1", "r2", "r3", "r4"]
    for m in masters:
        for rg in regimes:
            r = render(m, rg, tasks_root, args.seed)
            extra = f"snr={r.get('target_snr_db') or r.get('target_sir_db')}" if "bed" in r else "channel"
            print(f"{r['master']} -> {r['regime']}: {extra} sha={r['wav_sha256'][:10]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
