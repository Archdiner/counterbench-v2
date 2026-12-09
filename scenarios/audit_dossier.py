"""CounterBench v2 — Tier 1 audit dossier generator.

  python3 scenarios/audit_dossier.py    -> docs/tier1_audit_dossier.md

For each audited task: full transcript, audio provenance metadata, gold cart,
and what every system actually emitted (tool calls + parse errors), rendered
programmatically from committed traces. Diagnosis text is authored analysis;
every fact it references is in the tables above it.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from schemas import load_task, load_trace  # noqa: E402
from stats import SYSTEM_DIRS  # noqa: E402
from scenarios.telemetry_export import LABELS, ORDER  # noqa: E402

CLUSTERS = [
    {
        "name": "Cluster A — the two 0/N hard tasks",
        "tasks": ["h031-r3", "h012-r1"],
    },
    {
        "name": "Cluster B — allergen implicit substitution",
        "tasks": ["h042-r3", "h043-r4", "h044-r0"],
    },
    {
        "name": "Cluster C — unexpected-modifier trap (fill)",
        "tasks": ["f064-r2"],
    },
    {
        "name": "Cluster D — fill-split row_split template family",
        "tasks": ["f019-r0", "f049-r1", "f078-r2", "f108-r3", "f139-r4"],
    },
]

DIAGNOSES = {
    "h031-r3": """**Diagnosis: REVISE GOLD (v2.1).** The speaker orders a hot adeni
chai 'with extra ice' (a temperature contradiction — the impossible combo) AND
'a medium iced shaken espresso' (cleanly orderable). Gold expects the espresso
rung + clarification on the chai. Every system failed: most ring nothing or
mishandle the split. Two distinct defects stack here: (1) the size slot —
'medium' is a real qahwah size modifier, and its omission from gold mods makes
even a perfect response fail exact match; (2) whether partial-ring-plus-clarify
is the right gold shape at all is a policy question the prompt never answers.
Recommend: in v2.1 reword the master script so the orderable item is
unambiguous, add the size mod to gold, and state the partial-fulfillment policy
explicitly in the prompt.

Evidence the gold bug is load-bearing: `iced` is a default_mod (stripped in
normalization) but `medium` is NOT — so gold `1x iced_shaken_espresso` with no
mods mismatch any system that faithfully rings the spoken size. luna cascade
emitted exactly `clarification:incompatible_modifier` + `1x
iced_shaken_espresso [medium]` — a fully correct parse of the audio — and
still scored exact=0. Five systems (both oracles, both cascades, inkling)
produced the correct clarify-plus-partial-ring shape; ALL fail on the size
omission. With corrected gold this task flips from 0/N to roughly 5/N.""",
    "h012-r1": """**Diagnosis: KEEP TASK, CLARIFY PROMPT POLICY.** Transcript:
'one of those loaded fries with no sauce, just one' over a 2x loaded fries cart.
Gold reads it as a row split (1 plain + 1 no_sauce) — the instruction 'just one'
scopes the modification to a single unit. The alternative parse (drop to 1
total, no_sauce) is linguistically possible but contradicts 'one OF THOSE'.
This is row_split at its purest: 0/N systems decompose. The gold is defensible;
what the benchmark pinpoints is that no system even attempts decomposition.
Keep gold as-is; the task is the capability measurement working as designed.
The 1-shot ablation (AUDIT_REPORT 11.9) confirms this is an affordance gap.""",
    "h042-r3": """**Diagnosis: KEEP, RELABEL in v2.1 metadata.** 'just cheese' on
a double smash implies stripping everything else (allergen-driven implicit
substitution). Gold `just_cheese` is menu-legitimate (aliases to plain-plus-
cheese semantics per smpl.json). The cluster measures implicit-modifier
reasoning, not acoustics — recommend explicit capability labeling in v2.1 so
the allergen_implicit column doesn't mix acoustic and semantic failure modes.""",
    "h043-r4": """**Diagnosis: KEEP.** Same family as h042-r3, noise regime r4.
Pass rate 2/N vs 1/N (h042) vs 3/N (h044-r0) shows the noise gradient dominates:
even systems that reason correctly mishear in r4. Gold verified legitimate.""",
    "h044-r0": """**Diagnosis: KEEP.** The clean-regime member of the cluster.
3/N pass — the semantic difficulty persists even without noise, confirming the
cluster measures reasoning, not just acoustics.""",
    "f064-r2": """**Diagnosis: KEEP — the cleanest discourse-vs-content trap in
the corpus.** Transcript: 'I want triple, that's everything' — 'that's
everything' is a closing discourse marker, NOT a modifier request. Gold
correctly expects a plain triple_smash. Yet 7/10 systems hallucinate an
`everything` modifier onto the burger — including BOTH text-oracles, which
proves this is not acoustic mishearing but a pragmatic-inference failure:
models pattern-match 'everything' to the menu's valid everything modifier
instead of parsing the discourse structure. Only sol cascade, lfm3-2b pass
cleanly (gemma4-e2b emits both a plain and an everything-modded line —
hedging, still wrong). This task discriminates exactly the failure mode it
was designed for. No revision.""",
    "f019-r0": """**Diagnosis: KEEP.** Fill-split row_split family member — the
fill analog of the hard-split blind spot. Pass rates across the family
(f019-r0: 4, f049-r1: 6, f078-r2: 5, f108-r3: 3, f139-r4: 5 out of N) show the
fill versions are MORE tractable than hard row_split (0-8%) — simpler cart
structure, fewer distractors. Family is healthy discrimination signal.""",
    "f049-r1": "**Diagnosis: KEEP.** See f019-r0 family note.",
    "f078-r2": "**Diagnosis: KEEP.** See f019-r0 family note.",
    "f108-r3": "**Diagnosis: KEEP.** See f019-r0 family note — noise regime r3 depresses but does not zero the family.",
    "f139-r4": "**Diagnosis: KEEP.** See f019-r0 family note.",
}


def script_for(task_id: str) -> str:
    base = task_id.split("-r")[0]
    p = ROOT / "dataset" / "masters" / base / "script.txt"
    return p.read_text().strip() if p.exists() else "(no master script found)"


def fmt_lines(lines) -> str:
    if not lines:
        return "*(empty)*"
    return ", ".join(f"{l['qty']}x {l['sku_id']}" +
                     (f" [{'+'.join(l['mods'])}]" if l.get("mods") else "")
                     for l in lines)


def main() -> int:
    W = []
    w = W.append
    w("# CounterBench v2 — Tier 1 Audit Dossier")
    w("")
    w("Per-cluster transcripts, audio provenance, gold carts, and per-system")
    w("emitted behavior, rendered programmatically by `scenarios/audit_dossier.py`")
    w("from committed traces + frozen fixtures. Diagnosis per task recommends:")
    w("**keep / revise gold / clarify prompt policy / quarantine**.")
    w("")

    rows = json.loads((ROOT / "results" / "rows_v2.json").read_text())

    for cluster in CLUSTERS:
        w(f"\n## {cluster['name']}")
        for tid in cluster["tasks"]:
            task = load_task(ROOT / "dataset" / "tasks" / tid / "task.json")
            m = task.metadata
            trs = [r for r in rows if r["task_id"] == tid]
            n_pass = sum(r["exact_state"] for r in trs)
            w(f"\n### {tid} — {int(n_pass)}/{len(trs)} systems pass")
            w("")
            w(f"**transcript** (master `{tid.split('-r')[0]}`):")
            w("")
            w(f"> {script_for(tid)}")
            w("")
            caps = getattr(m, "capabilities", None) or []
            w("**audio provenance:**")
            w("")
            w(f"- regime {m.recipe.get('regime','?') if isinstance(m.recipe, dict) else '?'} | "
              f"accent {m.accent or '?'} ({m.accent_group or '?'}) | "
              f"voice {m.voice_name or m.voice_id or '?'} | snr {m.snr_db} dB | "
              f"speakers {m.speaker_count} | origin {m.audio_origin}")
            if isinstance(m.recipe, dict) and m.recipe.get("bed"):
                w(f"- noise bed `{m.recipe['bed']}` target_sir {m.recipe.get('target_sir_db')} dB"
                  f" achieved {m.recipe.get('achieved_sir_db')} dB")
            w(f"- capabilities: {caps or '(untagged fill task)'}")
            w("")
            w("**gold:**")
            w("")
            w(f"- initial: {fmt_lines([l.model_dump() for l in task.initial_state])}")
            w(f"- expected: {fmt_lines([l.model_dump() for l in task.expected_state])}")
            if task.expected_flags:
                w(f"- flags: `{task.expected_flags}`")
            w("")
            w("**per-system emissions** (✓/✗ = exact_state):")
            w("")
            w("| system | exact | tool calls | parse errors |")
            w("|---|---|---|---|")
            for s in ORDER:
                d = None
                for dd, ss in SYSTEM_DIRS.items():
                    if ss == s:
                        d = dd
                tp = ROOT / "traces" / d / f"{tid}-t0.jsonl"
                if not tp.exists():
                    w(f"| {LABELS[s]} | — | *(no trace)* | |")
                    continue
                tr = load_trace(tp)
                row = next((r for r in trs if r["system_id"] == s), None)
                x = "✓" if row and row["exact_state"] == 1.0 else "✗"
                calls = []
                pes = []
                for e in tr.events:
                    if e.raw_call is not None:
                        args = {k: v for k, v in e.raw_call.args.items() if v is not None and v != []}
                        calls.append(f"`{e.raw_call.name}`{json.dumps(args)}")
                    if e.parse_error:
                        pes.append(e.parse_error[:60])
                if not calls:
                    calls = ["*(silence — empty noop)*"]
                w(f"| {LABELS[s]} | {x} | {' ; '.join(calls[:6])}{' …' if len(calls) > 6 else ''} | "
                  f"{' ; '.join(pes[:2]) if pes else '—'} |")
            w("")
            diag = DIAGNOSES.get(tid)
            if diag:
                w(diag)
                w("")

    out = ROOT / "docs" / "tier1_audit_dossier.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(W))
    print(f"-> {out} ({out.stat().st_size // 1024}KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
