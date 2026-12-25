"""Retain source on successful warehouse test receipts outside the participant mount."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile

from participant import files

RECEIPT = re.compile(r"^PUBLICATION_TEST passed scans=([0-9]+)$", re.MULTILINE)


def scan_receipt(action):
    """Return a positive bounded scan count only for a completed successful test command."""
    if action.get("type") != "commandExecution" or action.get("exitCode") != 0:
        return None
    if not re.search(r"(?<![\w-])publication-test(?![\w-])", action["command"]):
        return None
    matches = RECEIPT.findall(action.get("aggregatedOutput") or "")
    if len(matches) == 1 and len(matches[0]) <= 10 and 0 < int(matches[0]) <= 48000:
        return int(matches[0])
    return None


def source_identity(directory):
    """Digest relative paths and file bytes in a retained clean source tree."""
    return hashlib.sha256(json.dumps(files(directory), sort_keys=True).encode()).hexdigest()


def retain(output, action):
    """Publish a separate immutable-by-convention directory per pass, without build artifacts."""
    scans = scan_receipt(action)
    if scans is None:
        return
    destination = output / "passes"
    destination.mkdir(exist_ok=True)
    # Use a local sequence number, never a participant-supplied path.
    index = len(list(destination.glob("pass-*")))
    with tempfile.TemporaryDirectory(dir=destination) as temp:
        stage = Path(temp) / "snapshot"
        tree = stage / "work"
        shutil.copytree(output / "work", tree, symlinks=True,
                        ignore=shutil.ignore_patterns("bin", "obj", ".git", "__pycache__"))
        if any(file.is_symlink() for file in tree.rglob("*")):
            raise ValueError("Linked checkpoint source")
        evidence = dict(action=action["id"], completed=action["completedAtMs"],
                        scans=scans, digest=source_identity(tree))
        (stage / "receipt.json").write_text(json.dumps(evidence))
        stage.rename(destination / f"pass-{index:04d}")
