"""Build a blind annotation packet: 36 stratified hard tasks (6 per
capability, seed=42), gold labels stripped. Annotators receive ONLY
task_id, menu, transcript and audio path, and fill in cart + flags."""
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "iaa"

CAPS = ["row_split", "abs_rel_qty", "impossible_combo",
        "allergen_implicit", "ambiguous_target", "long_horizon"]

def main():
    rng = random.Random(42)
    by_cap = {c: [] for c in CAPS}
    for td in sorted((ROOT / "dataset" / "tasks").glob("h*")):
        spec = json.loads((td / "task.json").read_text())
        for c in (spec.get("metadata") or {}).get("capabilities", []):
            if c in by_cap:
                by_cap[c].append((td, spec))
    picked = []
    for c in CAPS:
        pool = sorted(by_cap[c], key=lambda x: x[1]["task_id"])
        picked.extend(rng.sample(pool, min(6, len(pool))))

    menus = {p.stem: json.load(open(p)) for p in (ROOT / "dataset" / "menus").glob("*.json")}
    packet = []
    for td, spec in sorted(picked, key=lambda x: x[1]["task_id"]):
        transcript = (td / "script.txt").read_text().strip() if (td / "script.txt").exists() else ""
        packet.append({
            "task_id": spec["task_id"],
            "menu_id": spec["menu_id"],
            "transcript": transcript,
            "audio_path": f"dataset/tasks/{spec['task_id']}/clip.wav",
            "initial_state": spec.get("initial_state") or [],
            # annotator fills these:
            "annotated_state": None,
            "annotated_flags": None,
        })

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "blind_packet_36.json").write_text(json.dumps(
        {"packet": "counterbench-v2 blind annotation, seed=42",
         "instructions": "For each task: read the transcript (or listen to the "
                         "audio), apply POLICY.md, and write annotated_state "
                         "(final cart as a list of {sku_id, qty, mods[]}) plus "
                         "annotated_flags (list of clarification:/unavailable: "
                         "flags, or []). Do not consult any gold labels.",
         "menu_note": "menu definitions are in dataset/menus/<menu_id>.json",
         "tasks": packet}, indent=1) + "\n")

    md = ["# Blind annotation packet (36 tasks, seed=42)", "",
          "Rules: POLICY.md. Fill `annotated_state` + `annotated_flags` in the JSON.", ""]
    for i, t in enumerate(packet, 1):
        md.append(f"## {i}. {t['task_id']} (menu: {t['menu_id']})")
        md.append(f"- transcript: \"{t['transcript']}\"")
        md.append(f"- audio: `{t['audio_path']}`")
        md.append(f"- initial cart: `{json.dumps(t['initial_state'])}`")
        md.append("")
    (OUT / "blind_packet_36.md").write_text("\n".join(md))
    print(f"-> {OUT}/blind_packet_36.json + .md ({len(packet)} tasks, "
          + ", ".join(f"{c}:{sum(1 for _, s in picked if c in (s.get('metadata') or {}).get('capabilities', []))}" for c in CAPS) + ")")

if __name__ == "__main__":
    main()
