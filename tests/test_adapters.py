"""CounterBench v2 — open_audio adapter tests with mocked OpenAI-compatible
responses. Run: python3 tests/test_adapters.py"""
import json
import sys
import tempfile
import wave
import struct
import math
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from adapters.open_audio import run_task, parse_text_tool_calls
from schemas import load_menu, TaskFixture, TaskMeta

MENU = load_menu(ROOT / "dataset" / "menus" / "smpl.json")

def fake_wav(path):
    rate, n = 16000, 16000 * 2
    samples = [int(8000 * math.sin(2 * math.pi * 220 * i / rate)) for i in range(n)]
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(struct.pack(f"<{len(samples)}h", *samples))

def make_task(tmp):
    meta = TaskMeta(acoustic_category="clean", speech_end_ms=1500,
                    event_tags=["clean-base"], audio_origin="tts:test")
    return TaskFixture(task_id="x-r0", audio_path="clip.wav", menu_id="smpl",
                       initial_state=[], expected_state=[], expected_flags=[],
                       metadata=meta)

class Obj:
    def __init__(self, **kw): self.__dict__.update(kw)

def fake_response(tool_calls=None, content=None, model="m", ptok=100, ctok=20):
    msg = Obj(tool_calls=tool_calls, content=content)
    return Obj(choices=[Obj(message=msg)], model=model,
               usage=Obj(prompt_tokens=ptok, completion_tokens=ctok))

def tc(name, args):
    return Obj(function=Obj(name=name, arguments=json.dumps(args)))

results = []
def run(name, fn):
    try:
        fn(); results.append((name, True, ""))
    except Exception as e:
        results.append((name, False, f"{type(e).__name__}: {e}"))

def test_native_tool_calls():
    """native mode: tools kwarg sent, tool_calls parsed, cart executed."""
    class C:
        class chat:
            class completions:
                @staticmethod
                def create(**kw):
                    assert "tools" in kw, "tools kwarg missing in native mode"
                    assert len(kw["tools"]) == 5
                    return fake_response(tool_calls=[
                        tc("add_item", {"sku_id": "double_smash", "qty": 2, "mods": ["no_onions"]})])
    with tempfile.TemporaryDirectory() as td:
        wav = pathlib.Path(td) / "clip.wav"; fake_wav(wav)
        tr = run_task(C(), "m", make_task(td), MENU, wav, 0, "openaudio-test", False, None)
    muts = [e for e in tr.events if e.outcome_type.name == "state_mutation"]
    assert len(muts) == 1
    fin = tr.events[-1].state_after
    assert fin[0].sku_id == "double_smash" and fin[0].qty == 2 and fin[0].mods == ["no_onions"]

def test_text_fallback_parsing():
    """fallback mode: no tools kwarg, JSON array parsed from content."""
    class C:
        class chat:
            class completions:
                @staticmethod
                def create(**kw):
                    assert "tools" not in kw, "tools kwarg leaked in fallback mode"
                    payload = json.dumps([{"name": "add_item", "args": {"sku_id": "fries", "qty": 1, "mods": []}}])
                    return fake_response(content=payload)
    with tempfile.TemporaryDirectory() as td:
        wav = pathlib.Path(td) / "clip.wav"; fake_wav(wav)
        tr = run_task(C(), "m", make_task(td), MENU, wav, 0, "openaudio-test", True, None)
    fin = tr.events[-1].state_after
    assert fin and fin[0].sku_id == "fries"

def test_fallback_fences_and_prose():
    calls, note = parse_text_tool_calls('Sure! ```json\n[{"name": "remove_item", "args": {"line_index": 0}}]\n``` done')
    assert len(calls) == 1 and calls[0]["name"] == "remove_item", (calls, note)

def test_fallback_garbage():
    calls, note = parse_text_tool_calls("I cannot help with that")
    assert calls == [] and note

def test_native_textjson_fallback():
    """native mode where model ignores tools and emits text-json anyway:
    adapter still parses it (degraded but scored, not lost)."""
    class C:
        class chat:
            class completions:
                @staticmethod
                def create(**kw):
                    return fake_response(tool_calls=None,
                        content=json.dumps([{"name": "add_item", "args": {"sku_id": "fries", "qty": 3, "mods": []}}]))
    with tempfile.TemporaryDirectory() as td:
        wav = pathlib.Path(td) / "clip.wav"; fake_wav(wav)
        tr = run_task(C(), "m", make_task(td), MENU, wav, 0, "openaudio-test", False, None)
    fin = tr.events[-1].state_after
    assert fin and fin[0].qty == 3

def test_gpu_cost_accounting():
    """--gpu-hourly-usd writes cost_override_usd proportional to inference time."""
    class C:
        class chat:
            class completions:
                @staticmethod
                def create(**kw):
                    return fake_response(tool_calls=[tc("add_item", {"sku_id": "fries"})])
    with tempfile.TemporaryDirectory() as td:
        wav = pathlib.Path(td) / "clip.wav"; fake_wav(wav)
        tr = run_task(C(), "m", make_task(td), MENU, wav, 0, "openaudio-test", False, 0.80)
    assert "cost_override_usd" in tr.header.usage
    assert tr.header.usage["cost_override_usd"] >= 0
    assert "cost_basis" in tr.header.usage
    # and regrade honors the override
    from regrade import trace_cost
    assert trace_cost(tr.header.usage, {"components": {}}) == tr.header.usage["cost_override_usd"]

def test_no_cost_without_flag():
    class C:
        class chat:
            class completions:
                @staticmethod
                def create(**kw):
                    return fake_response(tool_calls=[tc("add_item", {"sku_id": "fries"})])
    with tempfile.TemporaryDirectory() as td:
        wav = pathlib.Path(td) / "clip.wav"; fake_wav(wav)
        tr = run_task(C(), "m", make_task(td), MENU, wav, 0, "openaudio-test", False, None)
    assert "cost_override_usd" not in tr.header.usage
    from regrade import trace_cost
    # unpriced open-model component -> None (n/a, never zero)
    assert trace_cost(tr.header.usage, {"components": {}}) is None

def test_api_error_becomes_trace_not_crash():
    class C:
        class chat:
            class completions:
                @staticmethod
                def create(**kw):
                    raise RuntimeError("400 bad request: audio format unsupported")
    with tempfile.TemporaryDirectory() as td:
        wav = pathlib.Path(td) / "clip.wav"; fake_wav(wav)
        tr = run_task(C(), "m", make_task(td), MENU, wav, 0, "openaudio-test", False, None)
    assert tr.header.stop_reason == "error"
    assert any("audio format" in (e.parse_error or "") for e in tr.events)

def test_audio_block_format():
    """the wire format is OpenAI input_audio with base64 wav."""
    captured = {}
    class C:
        class chat:
            class completions:
                @staticmethod
                def create(**kw):
                    captured.update(kw)
                    return fake_response(tool_calls=[tc("add_item", {"sku_id": "fries"})])
    with tempfile.TemporaryDirectory() as td:
        wav = pathlib.Path(td) / "clip.wav"; fake_wav(wav)
        run_task(C(), "m", make_task(td), MENU, wav, 0, "openaudio-test", False, None)
    content = captured["messages"][0]["content"]
    kinds = {c["type"] for c in content}
    assert kinds == {"text", "input_audio"}, kinds
    aud = [c for c in content if c["type"] == "input_audio"][0]
    assert aud["input_audio"]["format"] == "wav" and len(aud["input_audio"]["data"]) > 1000

if __name__ == "__main__":
    for nm, fn in sorted(((k, v) for k, v in list(globals().items()) if k.startswith("test_")), key=lambda kv: kv[0]):
        run(nm, fn)

    fails = [r for r in results if not r[1]]
    for nm, ok, err in results:
        print(("PASS " if ok else "FAIL ") + nm + (f": {err}" if err else ""))
    print(f"{len(results) - len(fails)}/{len(results)} adapter checks pass")
    sys.exit(1 if fails else 0)
