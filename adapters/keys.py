"""API key resolution: env var first, then known local .env files.
Never prints or logs key material."""
import os
from pathlib import Path

ENV_FILES = [
    Path(__file__).resolve().parent.parent / ".env",
    Path("/Users/asadr/Desktop/evals-hackathon/.env"),
    Path("/Users/asadr/Desktop/dental-recall/.env"),
    Path("/Users/asadr/Desktop/pitwall/.env"),
    Path("/Users/asadr/Desktop/zybit-lean/.env"),
]


def resolve_key(name: str) -> str | None:
    if os.environ.get(name):
        return os.environ[name]
    for f in ENV_FILES:
        if not f.exists():
            continue
        for line in f.read_text().splitlines():
            line = line.strip()
            if line.startswith(f"{name}="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None
