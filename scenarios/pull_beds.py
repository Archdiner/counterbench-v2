#!/usr/bin/env python3
"""Pull real noise beds from DEMAND (zenodo, CC BY-SA 3.0) and WHAM!
(S3, CC) using HTTP-range zip extraction — never downloads the full
monolithic archives. Everything written is reproducible: exact member
names, byte ranges implicit in the zips, sha256 in manifest.json.

  python3 scenarios/pull_beds.py            # full pull
"""
import hashlib
import io
import json
import wave
import sys
from pathlib import Path

import numpy as np
from remotezip import RemoteZip

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dataset" / "noise_beds"
SR = 16000

DEMAND = {
    # env -> (zenodo zip, member, seconds to keep)
    "demand_pcafeter": ("PCAFETER", "PCAFETER/ch01.wav", 90),
    "demand_presto":   ("PRESTO",   "PRESTO/ch01.wav",   90),
    "demand_dkitchen": ("DKITCHEN", "DKITCHEN/ch01.wav", 90),
}
DEMAND_URL = "https://zenodo.org/records/1227121/files/{env}_16k.zip?download=1"
WHAM_URL = "https://my-bucket-a8b4b49c25c811ee9a7e8bba05fa24c7.s3.amazonaws.com/wham_noise.zip"
WHAM_POOL_SIZE = 40          # distinct scenes committed to the repo
WHAM_MIN_SECONDS = 6.0       # short clips can't bed a full order


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def read_wav_bytes(b: bytes):
    try:
        with wave.open(io.BytesIO(b)) as w:
            nch, sw, sr = w.getnchannels(), w.getsampwidth(), w.getframerate()
            frames = w.readframes(w.getnframes())
        assert sw == 2, "expected 16-bit pcm"
        x = np.frombuffer(frames, dtype=np.int16)
        return x.reshape(-1, nch), sr, nch
    except wave.Error:
        # WHAM noise is IEEE-float wav (format 3) — scipy handles it
        from scipy.io import wavfile
        sr, x = wavfile.read(io.BytesIO(b))
        if x.dtype in (np.float32, np.float64):
            x = (x * 32767).astype(np.int16)
        if x.ndim == 1:
            x = x.reshape(-1, 1)
        return x, sr, x.shape[1]


def write_mono16(path: Path, x: np.ndarray):
    x = np.clip(x, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(x.tobytes())
    return sha(x.tobytes())


def pull_demand(manifest):
    for bed, (env, member, seconds) in DEMAND.items():
        if (OUT / f"{bed}.wav").exists() and "--cached" in sys.argv:
            print(f"  {bed}: cached")
            manifest["beds"][bed] = {"kind": "ambient", "source": "DEMAND", "environment": env,
                                     "member": member, "seconds": seconds,
                                     "url": DEMAND_URL.format(env=env), "license": "CC BY-SA 3.0",
                                     "citation": "Thiemann, Ito, Vincent — DEMAND, ICA 2013, doi:10.5281/zenodo.1227121",
                                     "sha256": sha((OUT / f"{bed}.wav").read_bytes())}
            continue
        url = DEMAND_URL.format(env=env)
        print(f"  {env}: opening zip remotely…")
        with RemoteZip(url) as z:
            raw = z.read(member)
        x, sr, nch = read_wav_bytes(raw)
        assert sr == SR, f"{env} sr {sr}"
        mono = x[:, 0]
        keep = mono[: seconds * SR]
        h = write_mono16(OUT / f"{bed}.wav", keep)
        manifest["beds"][bed] = {
            "kind": "ambient", "source": "DEMAND", "environment": env,
            "member": member, "seconds": seconds,
            "url": url, "license": "CC BY-SA 3.0",
            "citation": "Thiemann, Ito, Vincent — DEMAND, ICA 2013, doi:10.5281/zenodo.1227121",
            "sha256": h,
        }
        print(f"  {bed}: {seconds}s mono sha={h[:10]}")


def pull_wham(manifest):
    print("  wham: listing 17GB zip remotely…")
    with RemoteZip(WHAM_URL) as z:
        infos = {i.filename: i for i in z.infolist()
                 if i.filename.startswith("wham_noise/tr/") and i.filename.endswith(".wav")}
        # deterministic pick: sorted names, strided across the whole set so
        # scenes come from different sessions, min size ~ >= 7s stereo
        names = sorted(infos)
        stride = len(names) // (WHAM_POOL_SIZE * 4)
        picked = []
        for n in names[::stride]:
            est_seconds = infos[n].file_size / (SR * 2 * 2)  # stereo 16-bit
            if est_seconds >= WHAM_MIN_SECONDS:
                picked.append(n)
            if len(picked) >= WHAM_POOL_SIZE:
                break
        print(f"  wham: pulling {len(picked)} scenes")
        pool = OUT / "wham_pool"
        pool.mkdir(exist_ok=True)
        entries = []
        for i, n in enumerate(picked):
            raw = z.read(n)
            x, sr, nch = read_wav_bytes(raw)
            mono = x.mean(axis=1).astype(np.int16) if nch == 2 else x[:, 0]
            cid = n.split("/")[-1][:8]  # first wsj0 id chunk as compact scene id
            fn = f"wham_{i:02d}_{cid}.wav"
            h = write_mono16(pool / fn, mono)
            entries.append({"file": f"wham_pool/{fn}", "seconds": round(len(mono) / SR, 2),
                            "member": n, "sha256": h})
            if (i + 1) % 10 == 0:
                print(f"    {i+1}/{len(picked)}")
        manifest["beds"]["wham_pool"] = {
            "kind": "babble_pool", "source": "WHAM! noise dataset",
            "url": WHAM_URL, "license": "CC BY 4.0",
            "citation": "Wichern et al. — WHAM!: Extending Speech Separation to Noisy Environments, 2019",
            "note": "intelligible speech removed by dataset authors; cafe/restaurant/bar scenes",
            "scenes": entries,
        }
        print(f"  wham pool: {len(entries)} scenes committed")


def main():
    manifest = {"beds": {}}
    mpath = OUT / "manifest_ext.json"
    print("pulling DEMAND beds")
    pull_demand(manifest)
    print("pulling WHAM babble pool")
    pull_wham(manifest)
    mpath.write_text(json.dumps(manifest, indent=2))
    print(f"manifest -> {mpath}")


if __name__ == "__main__":
    sys.exit(main())
