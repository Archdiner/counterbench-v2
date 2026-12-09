"""CounterBench v2 — validator tests on synthetic WAVs in a tmp dataset.
Run: python3 tests/test_validate.py"""
import json
import math
import struct
import sys
import tempfile
import wave
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from validate import check_task, stamp_and_pad, speech_end_ms, InvariantError
from schemas import load_menu

MENU = {"menu_id": "smpl", "items": [{"id": "fries", "aliases": [], "required_slots": [], "default_mods": []}],
        "modifiers": []}

def wav(path, speech_ms, tail_ms, rate=16000, ch=1):
    n_s = rate * speech_ms // 1000
    n_t = rate * tail_ms // 1000
    samples = [int(12000 * math.sin(2 * 3.14159 * 220 * i / rate)) for i in range(n_s)]
    samples += [0] * n_t
    with wave.open(str(path), "wb") as w:
        w.setnchannels(ch); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(struct.pack(f"<{len(samples)}h", *samples))

def fixture(dir_, speech=1500, tail=1000, end_ms=1500, rate=16000, ch=1, sku="fries", tags=None, origin="fixture"):
    d = pathlib.Path(dir_)
    d.mkdir(parents=True, exist_ok=True)
    wav(d / "clip.wav", speech, tail, rate, ch)
    (d / "task.json").write_text(json.dumps({
        "task_id": d.name, "audio_path": "clip.wav", "menu_id": "smpl",
        "initial_state": [],
        "expected_state": [{"sku_id": sku, "qty": 1, "mods": []}],
        "expected_flags": [],
        "metadata": {"acoustic_category": "r0-clean", "snr_db": None,
                     "speaker_count": 1, "speech_end_ms": end_ms,
                     "event_tags": tags or ["clean-base"], "subtype": "",
                     "audio_origin": origin}}))
    return d

def run(name, fn):
    try:
        fn(); print(f"PASS {name}")
    except AssertionError as e:
        print(f"FAIL {name}: {e}"); sys.exit(1)

with tempfile.TemporaryDirectory() as td:
    menus = {"smpl": load_menu(ROOT / "dataset/menus/smpl.json")}
    menus = {"smpl": type("M", (), {"items": [type("I", (), {"id": "fries"})()]})()}

    def test_clean_passes():
        d = fixture(f"{td}/ok1")
        assert check_task(d, menus) == []

    def test_stereo_rejected():
        d = fixture(f"{td}/stereo", ch=2)
        assert any("channels" in e for e in check_task(d, menus)), check_task(d, menus)

    def test_wrong_rate_rejected():
        d = fixture(f"{td}/rate", rate=8000)
        assert any("Hz" in e for e in check_task(d, menus))

    def test_bad_tail_rejected():
        d = fixture(f"{td}/tail", tail=300)
        assert any("tail" in e for e in check_task(d, menus)), check_task(d, menus)

    def test_unknown_sku_rejected():
        d = fixture(f"{td}/sku", sku="unicorn_burger")
        assert any("sku" in e.lower() for e in check_task(d, menus))

    def test_speech_end_detected():
        d = fixture(f"{td}/vad")
        end = speech_end_ms(d / "clip.wav")
        assert 1400 <= end <= 1800, end

    def test_stamp_fixes():
        d = fixture(f"{td}/stamp", end_ms=0)
        end = stamp_and_pad(d)
        assert end > 0
        assert check_task(d, menus) == [], check_task(d, menus)

    def test_bad_tags_rejected():
        d = fixture(f"{td}/badtag", tags=["rollback", "offmenu"])
        assert any("primary event tag" in e for e in check_task(d, menus))
        d2 = fixture(f"{td}/oldtag", tags=["clear"])
        assert any("primary event tag" in e for e in check_task(d2, menus))

    def test_bad_origin_rejected():
        d = fixture(f"{td}/noorigin", origin="")
        assert any("audio_origin" in e for e in check_task(d, menus))
        d2 = fixture(f"{td}/ttsok", origin="tts:openai")
        assert check_task(d2, menus) == []

    def test_stateful_needs_initial_state():
        d = fixture(f"{td}/stateful-empty", tags=["stateful-edit"])
        assert any("initial_state" in e for e in check_task(d, menus))

if __name__ == "__main__":
    run("clean fixture passes", test_clean_passes)
    run("stereo rejected", test_stereo_rejected)
    run("wrong sample rate rejected", test_wrong_rate_rejected)
    run("bad tail rejected", test_bad_tail_rejected)
    run("unknown sku rejected", test_unknown_sku_rejected)
    run("VAD finds speech end", test_speech_end_detected)
    run("--stamp fixes fixture", test_stamp_fixes)
    run("tag taxonomy enforced", test_bad_tags_rejected)
    run("audio_origin enforced", test_bad_origin_rejected)
    run("stateful-edit needs initial_state", test_stateful_needs_initial_state)
    print("10/10 validator cases pass")
