"""Supply the qualified relationship guide for new Load Search author and reviewer packets."""
from pathlib import Path
import shutil

from cohesive_evals.evidence import read_json, sha


def guide(matched):
    """Reject any deviation from the notes-only condition chosen for the new baseline."""
    path = matched / "SDK.md"
    expected = read_json(matched / "paths/manifest.json")["treatments"]["notes"]
    if expected != {"SDK.md": sha(path)}:
        raise ValueError("Guide differs from the qualified relationship notes")
    return path


def apply_guide(matched, work, arm):
    """Install the current notes in a fresh Cohesive packet and reject runner leakage."""
    if arm not in ("Cohesive", "Conventional") or (work / "preview.sh").exists():
        raise ValueError("Invalid baseline packet")
    target = work / "SDK.md"
    if arm == "Cohesive":
        shutil.copyfile(guide(matched), target)
    elif target.exists():
        raise ValueError("Cohesive guide in conventional packet")
