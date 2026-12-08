"""CounterBench v2 — noise bed extraction from v1 Ithaca counter tapes.

  python3 scenarios/extract_beds.py

Sources (real counter recordings, never synthetic):
  rec24/full.m4a  — SMPL Burger, grill + crowd, hot floor (~-21 dBFS)
  rec25/full.mp3  — Qahwah House, quieter cafe ambient (~-32 dBFS)

Beds are machine-selected energy runs, concatenated with 50 ms crossfades:
  bed_cafe_r1.wav   quiet-run ambient slices, rec25  (R1 busy-counter)
  bed_floor_r2.wav  quiet-run ambient slices, rec24  (R2 heavy-floor)
  bed_talker_r3.wav sustained-speech slices, rec25   (R3 crosstalk)

Machine selection is documented honestly in manifest.json: segments are
energy-classified, not human-verified. Every slice records source file,
timestamps and sha256 so beds are regenerable and auditable.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
V1 = Path.home() / "Desktop" / "evals-hackathon" / "data" / "real"
OUT = ROOT / "dataset" / "noise_beds"
SR = 16000

# Windows are selected by scan_windows() below: energy-classified runs that
# NEVER overlap any v1 task window (tasks.yaml start/end). Overlapping the
# eval tape would leak test speech into noise beds — caught by
# tests/test_degrade.py "noise beds never overlap wild windows".


def task_exclusions(rec: str) -> list[tuple[float, float]]:
    import yaml
    spec = yaml.safe_load((V1 / rec / "tasks.yaml").read_text())
    return [(float(t["start_sec"]), float(t["end_sec"])) for t in spec["tasks"]
            if t.get("start_sec") is not None]


def scan_windows(x: np.ndarray, exclusions, mode: str, n_pick: int,
                 min_len: float = 1.5) -> list[tuple[float, float]]:
    """mode='quiet': longest low-energy runs; mode='speech': sustained
    high-energy runs. Anything intersecting an exclusion is dropped."""
    win = SR // 10
    nw = len(x) // win
    rms = np.sqrt((x[:nw * win].reshape(nw, win).astype(np.float32) ** 2).mean(axis=1))
    db = 20 * np.log10(np.maximum(rms, 1) / 32768)
    thresh = np.percentile(db, 25) if mode == "quiet" else np.percentile(db, 60)
    mask = db < thresh if mode == "quiet" else db > thresh
    runs, start = [], None
    for i, m in enumerate(mask):
        if m and start is None:
            start = i
        elif not m and start is not None:
            runs.append((start / 10, i / 10))
            start = None
    if start is not None:
        runs.append((start / 10, nw / 10))
    def overlaps(a, b):
        return any(a < eb and ea < b for ea, eb in exclusions)
    minlen = min_len if mode == "quiet" else 4.0
    clean = [(a, b) for a, b in runs if b - a >= minlen and not overlaps(a, b)]
    clean.sort(key=lambda w: -(w[1] - w[0]))
    # spread picks across the tape: greedy longest-first, no two within 20s
    picked = []
    for w in clean:
        if all(abs(w[0] - p[0]) > 20 for p in picked):
            picked.append(w)
        if len(picked) >= n_pick:
            break
    return sorted(picked)


def decode(src: Path, dest: Path) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
                    "-ac", "1", "-ar", str(SR), str(dest)], check=True)


def load_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).copy()


def slice_wav(x: np.ndarray, a: float, b: float) -> np.ndarray:
    return x[int(a * SR):int(b * SR)]


def concat_xfade(segs: list[np.ndarray], xfade_ms: int = 50) -> np.ndarray:
    xf = SR * xfade_ms // 1000
    out = segs[0].astype(np.float32)
    for s in segs[1:]:
        s = s.astype(np.float32)
        n = min(xf, len(out), len(s))
        t = np.linspace(0, 1, n)
        blended = out[-n:] * (1 - t) + s[:n] * t
        out = np.concatenate([out[:-n], blended, s[n:]])
    peak = np.max(np.abs(out)) or 1.0
    if peak > 32000:
        out = out * (32000 / peak)
    return out.astype(np.int16)


def write_wav(path: Path, x: np.ndarray) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(x.tobytes())


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {"selection": "machine energy-scan, not human-verified",
                "sources": {}, "beds": {}}
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        recs = {}
        for name, src in [("rec24", V1 / "rec24" / "full.m4a"),
                          ("rec25", V1 / "rec25" / "full.mp3")]:
            dec = td / f"{name}.wav"
            decode(src, dec)
            recs[name] = load_wav(dec)
            manifest["sources"][name] = {
                "file": str(src), "venue": "SMPL Burger" if name == "rec24" else "Qahwah House",
                "sha256_16khz_mono_decode": sha256(dec)}

        beds = {
            "bed_cafe_r1": ("rec25", scan_windows(recs["rec25"], task_exclusions("rec25"), "quiet", 6)),
            "bed_floor_r2": ("rec24", scan_windows(recs["rec24"], task_exclusions("rec24"), "quiet", 6)),
            "bed_talker_r3": ("rec25", scan_windows(recs["rec25"], task_exclusions("rec25"), "speech", 3)),
        }
        for bed, (rec, windows) in beds.items():
            if len(windows) < 2:
                raise SystemExit(f"{bed}: only {len(windows)} exclusion-clean windows — inspect tape")
        for bed, (rec, windows) in beds.items():
            segs = [slice_wav(recs[rec], a, b) for a, b in windows]
            x = concat_xfade(segs)
            dest = OUT / f"{bed}.wav"
            write_wav(dest, x)
            manifest["beds"][bed] = {
                "file": f"{bed}.wav", "source_recording": rec,
                "windows_s": windows, "duration_s": round(len(x) / SR, 2),
                "sha256": sha256(dest),
                "character": {"bed_cafe_r1": "cafe ambient room tone",
                              "bed_floor_r2": "grill/crowd heavy floor",
                              "bed_talker_r3": "competing counter speech"}[bed]}
            print(f"{bed}: {len(x)/SR:.1f}s from {rec} ({len(windows)} slices)")

    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print("manifest.json written")


if __name__ == "__main__":
    sys.exit(main() or 0)
