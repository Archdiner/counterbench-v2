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

# (start_s, end_s) windows picked from the energy scan documented above.
# quiet runs = low-energy relative floor of each tape; speech runs =
# sustained high-energy stretches (>= 4 s, >= p60 loudness).
CAFE_QUIET = [(36.5, 38.2), (45.9, 47.9), (538.4, 539.9),
              (1229.3, 1231.9), (1736.5, 1738.2), (2328.9, 2333.6)]
FLOOR_QUIET = [(562.6, 566.3), (668.1, 669.8), (679.2, 681.9),
               (694.4, 697.0), (747.8, 749.4), (759.9, 766.8)]
TALKER_SPEECH = [(251.8, 256.2), (325.5, 329.8), (2138.3, 2142.3)]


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
            "bed_cafe_r1": ("rec25", CAFE_QUIET),
            "bed_floor_r2": ("rec24", FLOOR_QUIET),
            "bed_talker_r3": ("rec25", TALKER_SPEECH),
        }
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
