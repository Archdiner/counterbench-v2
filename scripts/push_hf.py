"""Validate hf_export/ and optionally upload to HuggingFace.
Default mode is --dry-run: validates files, sizes, YAML frontmatter,
checksums and scans for sensitive tokens. No upload occurs in dry-run."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "hf_export"

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"sk-proj-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"hf_[A-Za-z0-9]{20,}"),
    re.compile(r"AKASH_API_KEY\s*=\s*\S+"),
    re.compile(r"OPENAI_API_KEY\s*=\s*\S+"),
    re.compile(r"/Users/[A-Za-z0-9_\-]+"),
]

def fail(msg):
    print(f"FAIL: {msg}", file=sys.stderr)
    sys.exit(1)

def validate() -> dict:
    if not OUT.exists():
        fail("hf_export/ missing; run scripts/export_hf.py first")
    required = ["hard.jsonl", "fill.jsonl", "menu.json",
                "results_v2_core.jsonl", "results_v2_ablations.jsonl",
                "README.md", "CHECKSUMS.sha256"]
    report = {}
    for fn in required:
        fp = OUT / fn
        if not fp.exists():
            fail(f"missing {fn}")
        report[fn] = fp.stat().st_size

    # checksum verification
    for line in (OUT / "CHECKSUMS.sha256").read_text().splitlines():
        digest, fn = line.split(None, 1)
        actual = hashlib.sha256((OUT / fn.strip()).read_bytes()).hexdigest()
        if actual != digest.strip():
            fail(f"checksum mismatch: {fn}")

    # JSONL parse validation
    for fn in ("hard.jsonl", "fill.jsonl", "results_v2_core.jsonl", "results_v2_ablations.jsonl"):
        n = 0
        for line in open(OUT / fn):
            json.loads(line)
            n += 1
        report[fn + ":rows"] = n

    # dataset card frontmatter
    card = (OUT / "README.md").read_text()
    if not card.startswith("---\n"):
        fail("README.md missing YAML frontmatter")
    fm = card.split("---\n", 2)[1]
    for key in ("license:", "task_categories:", "language:", "size_categories:", "configs:"):
        if key not in fm:
            fail(f"frontmatter missing {key}")

    # secret scan across all export files
    for fp in OUT.iterdir():
        if fp.is_file():
            text = fp.read_text(errors="replace")
            for pat in SECRET_PATTERNS:
                m = pat.search(text)
                if m:
                    fail(f"sensitive pattern in {fp.name}: {pat.pattern[:30]}")

    # size sanity
    total_mb = sum(v for k, v in report.items() if not k.endswith(":rows")) / 1e6
    report["total_mb"] = round(total_mb, 2)
    return report

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", default=True)
    ap.add_argument("--push", action="store_true", help="actually upload (requires HF_TOKEN and huggingface_hub)")
    ap.add_argument("--repo", default="counterbench/counterbench-v2")
    args = ap.parse_args()

    report = validate()
    print("validation passed:")
    for k, v in report.items():
        print(f"  {k}: {v}")

    if not args.push:
        print("\ndry-run only. to upload: python3 scripts/push_hf.py --push --repo <namespace>/<name>")
        return 0

    import os
    token = os.environ.get("HF_TOKEN")
    if not token:
        fail("HF_TOKEN not set")
    from huggingface_hub import HfApi
    api = HfApi(token=token)
    api.create_repo(args.repo, repo_type="dataset", exist_ok=True)
    api.upload_folder(folder_path=str(OUT), repo_id=args.repo, repo_type="dataset")
    print(f"uploaded to https://huggingface.co/datasets/{args.repo}")

if __name__ == "__main__":
    sys.exit(main() or 0)
