"""Reconstruct the revised stage 12 guide and check the private dispatch differences."""
import argparse
from hashlib import sha256
from pathlib import Path

from cohesive_evals.evidence import read_json, sha

HERE = Path(__file__).resolve().parent


def check(original, revised, locked, sdk):
    """Require the tested guide insertion, identical starter bytes and unchanged feed and prompts."""
    study = read_json(HERE / "manifest.json")
    parent = read_json(HERE.parent / "manifest.json")
    if study["matched"] != sha(HERE.parent / "manifest.json") or study["parent"] != sha(locked / "manifest.json"):
        raise ValueError("Unexpected parent study")
    packet = locked / "Cohesive12/work/SDK.md"
    expected = read_json(locked / "manifest.json")["packets"]["Cohesive12"]["work/SDK.md"]
    if sha(packet) != expected:
        raise ValueError("Unexpected original guide")
    doc = (sdk / "src/Cohesive.Relations/rooted-view.md").read_text()
    section = doc[doc.index("### Filter children and check changes"):doc.index("## Apply a batch of changes")]
    marker = "## Project a record or initialize a DTO"
    guide = packet.read_text().replace(marker, section + marker, 1)
    if sha256(guide.encode()).hexdigest() != study["guide"]:
        raise ValueError("Unexpected guide revision")
    schedule = [row for row in parent["schedule"] if row["stage"] == 12]
    if schedule != study["schedule"] or len(schedule) != 8:
        raise ValueError("Changed schedule")
    for row in schedule:
        name = row["name"]
        before = original / name
        after = revised / name
        dispatch = read_json(before / "dispatch.json")
        if row["arm"] == "Cohesive":
            if dispatch["inputs"]["SDK.md"] != expected:
                raise ValueError("Unexpected prior guide")
            dispatch["inputs"]["SDK.md"] = study["guide"]
        if dispatch != read_json(after / "dispatch.json") or sha(before / "initial.cs") != sha(after / "initial.cs"):
            raise ValueError(f"Different inputs for {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("original", "revised", "locked", "sdk"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    check(args.original, args.revised, args.locked, args.sdk)
