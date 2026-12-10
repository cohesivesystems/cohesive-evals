"""Deterministic hashes and readable JSON evidence shared across scenarios."""

import gzip
import hashlib
import json
from pathlib import Path


def sha(path: Path) -> str:
    """Hash exact file bytes; missing evidence raises instead of producing a placeholder."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dump(path: Path, value: object) -> None:
    """Write UTF-8 JSON evidence without silently creating an unexpected output location."""
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def read_json(path: Path):
    """Read one JSON evidence file, propagating missing files and malformed JSON."""
    return json.loads(path.read_bytes())


def trace_events(path: Path):
    """Stream a compressed controller transcript in its original line order."""
    with gzip.open(path) as stream:
        for line in stream:
            yield json.loads(line)
