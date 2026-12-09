#!/usr/bin/env python3
"""Regenerate the frozen v2.0 mixed-audio corpus from committed masters.

Renders every fill/hard task in regimes R1/R2/R4 (133 clips) from
dataset/masters using the locked recipe in each task's committed task.json,
and (with --verify) checks the output bytes against the frozen wav_sha256.

R3 crosstalk clips (43) cannot regenerate: the v1 talker pool was withdrawn
in v2.0 for consent reasons (LICENSES.md). They print as SKIP, never error.

Never writes task.json — renders land in a scratch dir and only clip.wav is
copied into the task dir (or nowhere, in --check-only mode).

  python3 scripts/pull_beds.py                    # fetch external beds once
  python3 scripts/render_corpus.py --verify       # render + hash-verify
  python3 scripts/render_corpus.py --verify --check-only   # no file writes
"""
import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import degrade  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true",
                    help="verify rendered bytes against frozen wav_sha256")
    ap.add_argument("--check-only", action="store_true",
                    help="verify without copying clip.wav into task dirs")
    ap.add_argument("--task", help="single task id prefix, e.g. f031")
    args = ap.parse_args()

    tasks_root = ROOT / "dataset" / "tasks"
    masters_root = ROOT / "dataset" / "masters"
    targets = sorted(
        d for d in tasks_root.iterdir()
        if d.is_dir() and d.name[0] in "fh" and "-r" in d.name
        and not d.name.endswith("-r0")
        and (not args.task or d.name.startswith(args.task)))

    n_ok = n_mismatch = n_skip_bed = n_skip_r3 = n_err = 0
    mismatches = []
    with tempfile.TemporaryDirectory() as td:
        scratch = Path(td)
        for d in targets:
            tid = d.name
            regime = tid.rsplit("-r", 1)[1]
            task = json.loads((d / "task.json").read_text())
            recipe = task.get("metadata", {}).get("recipe", {})
            frozen = recipe.get("wav_sha256")
            if regime == "3":
                n_skip_r3 += 1
                continue
            base = tid.rsplit("-r", 1)[0]
            master = masters_root / base
            if not master.is_dir():
                print(f"ERR  {tid}: master {base} missing")
                n_err += 1
                continue
            try:
                r = degrade.render(master, f"r{regime}", scratch,
                                   seed=recipe.get("seed", 0))
            except FileNotFoundError:
                n_skip_bed += 1
                if n_skip_bed == 1:
                    print(f"SKIP {tid} (r{regime}): external bed absent — "
                          "run python3 scripts/pull_beds.py first")
                continue
            except RuntimeError as e:
                # task.json overwrite guard: scratch dirs are fresh, so this
                # means something structural — surface it
                print(f"ERR  {tid}: {e}")
                n_err += 1
                continue
            if args.verify:
                if r["wav_sha256"] == frozen:
                    n_ok += 1
                else:
                    n_mismatch += 1
                    mismatches.append(tid)
            else:
                n_ok += 1
            if not args.check_only:
                shutil.copy2(scratch / tid / "clip.wav", d / "clip.wav")

    print()
    print(f"rendered+verified: {n_ok}  mismatch: {n_mismatch}  "
          f"bed-absent skips: {n_skip_bed}  errors: {n_err}")
    print(f"SKIP r3 crosstalk: {n_skip_r3} clips cannot regenerate — v1 talker "
          "pool withdrawn (LICENSES.md); CC0 replacement planned for v2.1")
    if mismatches:
        print("MISMATCHED:", ", ".join(mismatches[:10]))
        return 1
    if n_err:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
