"""Measure staged files and validate identities independently of campaign execution."""

from hashlib import sha256
import json
from pathlib import Path

from ..evidence import sha


def fingerprint(value):
    """Identify structured evidence independent of JSON indentation and key order."""
    data = json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return sha256(data.encode()).hexdigest()


def inventory(root: Path, *, allowed_links=None):
    """Hash ordinary input files. Only trusted sources may name exact public file links."""
    if root.is_symlink() or not root.is_dir():
        raise ValueError(f"Expected an ordinary directory at {root}")
    links = allowed_links or {}
    result = {}
    for item in sorted(root.rglob("*")):
        name = item.relative_to(root).as_posix()
        if item.is_symlink():
            if name not in links or item.resolve() != links[name] or not item.is_file():
                raise ValueError(f"Unexpected link at {item}")
        elif item.is_dir():
            continue
        if not item.is_file() or item.stat().st_nlink != 1:
            raise ValueError(f"Unexpected link or special file at {item}")
        result[name] = sha(item)
    return result


def label(value, field):
    """Reject ambiguous labels rather than recording a padded identity as a new arm or model."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing {field}")
    if value != value.strip():
        raise ValueError(f"Whitespace around {field}")
    return value


def digest(value):
    """Reject malformed SHA-256 records, including placeholders in missing evidence."""
    if (not isinstance(value, str) or len(value) != 64
            or any(c not in "0123456789abcdef" for c in value)):
        raise ValueError("Expected a SHA-256 digest")
    return value
