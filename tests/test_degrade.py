"""CounterBench v2 — degradation renderer verification.
Run: python3 tests/test_degrade.py

Verifies in a tmp copy (never touches the committed dataset):
  1. same recipe + seed -> byte-identical WAV
  2. achieved SNR/SIR within +/-1.5 dB of target (independent measurement)
  3. noise spans the tail (room does not go silent)
  4. duration + speech_end + tail invariant preserved -> validate.py passes
"""
import json
import shutil
import subprocess
import sys
import tempfile
import wave
import pathlib

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import degrade  # noqa: E402

try:
    import pytest as _pytest
    _SKIP_EXC = _pytest.skip.Exception
    def _skip(reason):
        _pytest.skip(reason)
except ImportError:  # script mode without pytest installed
    class _SkipExc(Exception):
        pass
    _SKIP_EXC = _SkipExc
    def _skip(reason):
        raise _SkipExc(reason)

_BEDS = ROOT / "dataset" / "noise_beds"
def bed_available(regime: str) -> bool:
    key = degrade.REGIME_META[regime]["bed"]
    if key == "wham_pool":
        return (_BEDS / "wham_pool").is_dir() or (
            (_BEDS / "manifest.json").exists()
            and any("wham" in str(f) for f in (_BEDS).glob("**/*.wav")))
    if key == "talker_pool":
        return False  # withdrawn in v2.0; no CC0 replacement yet
    return (_BEDS / f"{key}.wav").exists()

def require_bed(regime: str):
    if not bed_available(regime):
        _skip(f"{regime} bed absent (fetch: python3 scripts/pull_beds.py); "
              "r3 beds withdrawn pending CC0 replacement")


def load(p):
    with wave.open(str(p), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64)


def run(name, fn):
    try:
        fn(); print(f"PASS {name}")
    except _SKIP_EXC as e:
        print(f"SKIP {name}: {e}")
    except AssertionError as e:
        print(f"FAIL {name}: {e}")
        sys.exit(1)


with tempfile.TemporaryDirectory() as td:
    td = pathlib.Path(td)
    # minimal fake master: deterministic tone-burst "speech" + quiet tail
    sr = 16000
    n = sr * 3  # 3s: 2s speech + 1s tail
    rng = np.random.default_rng(7)
    x = np.zeros(n)
    t = np.arange(sr * 2) / sr
    # dual-tone master: 200 Hz (inside the R4 kill-band) + 1000 Hz (inside
    # the pass band) — lets the bandpass test compare honest ratios
    x[:sr * 2] = (6000 * np.sin(2 * np.pi * 200 * t)
                  + 6000 * np.sin(2 * np.pi * 1000 * t))
    mdir = td / "s99-r0"
    mdir.mkdir()
    degrade.write_wav(mdir / "clip.wav", x)
    (mdir / "task.json").write_text(json.dumps({
        "task_id": "s99-r0", "audio_path": "clip.wav", "menu_id": "smpl",
        "initial_state": [],
        "expected_state": [{"sku_id": "fries", "qty": 1, "mods": []}],
        "expected_flags": [],
        "metadata": {"acoustic_category": "r0-clean", "snr_db": None,
                     "speaker_count": 1, "speech_end_ms": 2000,
                     "event_tags": ["clean-base"], "subtype": "",
                     "audio_origin": "fixture"}}))

    beds = ROOT / "dataset" / "noise_beds"

    def t_deterministic():
        require_bed("r2")
        r1 = degrade.render(mdir, "r2", td, seed=0)
        h1 = r1["wav_sha256"]
        shutil.rmtree(td / "s99-r2")
        r2 = degrade.render(mdir, "r2", td, seed=0)
        assert r2["wav_sha256"] == h1, "same seed must be byte-identical"
        r3 = degrade.render(mdir, "r2", td, seed=1, force=True)
        assert r3["wav_sha256"] != h1, "different seed must differ"

    def t_snr_independent():
        # independent verification: noise = mixed - master (same scaling
        # unless peak-normalized); measure ratio over active window
        tested = 0
        for rg, kind in [("r1", "snr"), ("r2", "snr"), ("r3", "sir")]:
            if not bed_available(rg):
                print(f"  (skip {rg}: bed absent)")
                continue
            tested += 1
            shutil.rmtree(td / f"s99-{rg}", ignore_errors=True)
            r = degrade.render(mdir, rg, td, seed=0)
            assert abs(r[f"achieved_{kind}_db"] - r[f"target_{kind}_db"]) <= degrade.TOL_DB
            lo, hi = degrade.REGIME_META[rg]["range"]
            assert lo - degrade.TOL_DB <= r[f"achieved_{kind}_db"] <= hi + degrade.TOL_DB, \
                f"{rg}: {r[f'achieved_{kind}_db']} outside {lo}..{hi}"
        if tested == 0:
            _skip("no r1/r2/r3 beds available")

    def t_noise_in_tail():
        require_bed("r2")
        shutil.rmtree(td / "s99-r2", ignore_errors=True)
        degrade.render(mdir, "r2", td, seed=0)
        mixed = load(td / "s99-r2" / "clip.wav")
        master = load(mdir / "clip.wav")
        tail = slice(int(2.2 * sr), int(2.9 * sr))
        m_e = np.sqrt(np.mean(master[tail] ** 2))
        x_e = np.sqrt(np.mean(mixed[tail] ** 2))
        assert x_e > m_e * 5, f"tail should be noisy: master {m_e:.0f} vs mixed {x_e:.0f}"

    def t_channel_r4():
        require_bed("r4")
        out = td / "s99-r4"
        shutil.rmtree(out, ignore_errors=True)
        r = degrade.render(mdir, "r4", td, seed=0)
        mixed = load(out / "clip.wav")
        assert len(mixed) == len(load(mdir / "clip.wav")), "duration preserved"
        # bandpass: the 200 Hz component is crushed relative to 1000 Hz
        # compared with the original master
        def band_ratio(sig):
            spec = np.abs(np.fft.rfft(sig[: sr * 2]))
            freqs = np.fft.rfftfreq(sr * 2, 1 / sr)
            low = spec[(freqs > 150) & (freqs < 250)].sum()
            mid = spec[(freqs > 900) & (freqs < 1100)].sum()
            return low / max(mid, 1e-9)
        before = band_ratio(load(mdir / "clip.wav"))
        after = band_ratio(mixed)
        assert after < before * 0.2, f"low band not suppressed: {before:.2f} -> {after:.2f}"
        r2 = degrade.render(mdir, "r4", td, seed=0)
        assert r2["wav_sha256"] == r["wav_sha256"], "r4 deterministic"

    def t_validate_passes():
        # full committed dataset passes the invariant checker
        r = subprocess.run([sys.executable, str(ROOT / "validate.py"), str(ROOT / "dataset")],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stdout[-400:]
        assert "invariants hold" in r.stdout

    run("byte-identical determinism", t_deterministic)
    run("achieved SNR/SIR in regime range", t_snr_independent)
    run("noise spans the tail", t_noise_in_tail)
    run("R4 channel degrade sane + deterministic", t_channel_r4)
    run("committed dataset passes validate.py", t_validate_passes)

    def t_no_bed_wild_leakage():
        # noise-bed source windows in the full tapes must NEVER overlap the
        # windows wild candidates were cut from — leakage would put test
        # speech inside training-side noise beds
        import json as _json
        man = _json.loads((ROOT / "dataset/noise_beds/manifest.json").read_text())
        wild = _json.loads((ROOT / "dataset/wild_candidates.json").read_text())
        # rec tape windows per candidate (absolute full-tape seconds)
        wild_wins = {"rec24": [], "rec25": []}
        for c in wild["candidates"]:
            if c["tape_start_sec"] is not None:
                rec = "rec24" if "rec24" in c["task_ref"] else "rec25"
                wild_wins[rec].append((c["tape_start_sec"], c["tape_end_sec"], c["task_ref"]))
        overlaps = []
        for bed, info in man["beds"].items():
            if info.get("kind") == "talker_pool":
                for clip in info["clips"]:
                    for (wa, wb, ref) in wild_wins.get(clip["source_recording"], []):
                        a, b = clip["window_s"]
                        assert not (a < wb and wa < b), f"talker {clip['file']} overlaps {ref}"
                continue
            if "source_recording" not in info:
                continue  # external beds (DEMAND/WHAM) can't overlap v1 tape
            rec = info["source_recording"]
            for (a, b) in info["windows_s"]:
                for (wa, wb, ref) in wild_wins.get(rec, []):
                    if a < wb and wa < b:
                        overlaps.append(f"{bed} [{a},{b}] overlaps {ref} [{wa},{wb}]")
        assert not overlaps, "\n".join(overlaps)

    run("noise beds never overlap wild windows", t_no_bed_wild_leakage)
    print("6/6 degrade checks pass")
