"""Stage the package capability index as a single non-executable project comment."""
import argparse
from pathlib import Path
import shutil
from unittest.mock import patch
import xml.etree.ElementTree as ET

from cohesive_evals.evidence import read_json, sha
import counts_study as baseline
from counts_study import checks, original, starter, study

HERE = Path(__file__).resolve().parent
HEADING = "Cohesive.Relations SDK capability index"


def annotate(project):
    """Insert the index after the project tag, rejecting any change to MSBuild elements."""
    before = project.read_bytes()
    first, rest = before.split(b"\n", 1)
    if not first.startswith(b"<Project ") or not first.endswith(b">"):
        raise ValueError(project)
    entries = (HERE / "index.md").read_text()
    comment = f"<!-- {HEADING}\n{entries}Examples and usage in SDK.md.\n-->\n".encode()
    after = first + b"\n" + comment + rest
    if (after.replace(comment, b"", 1) != before
            or ET.canonicalize(before) != ET.canonicalize(after).replace(">\n\n", ">\n", 1)):
        raise ValueError(project)
    project.write_bytes(after)


def manifest(args, prepare=False):
    """Verify the previous seal and require every treatment packet to match its expected bytes."""
    parent = baseline.HERE / "manifest.json"
    old = read_json(parent)
    if (old != read_json(args.previous / "packets/manifest.json") or old["binary"] != sha(args.binary)
            or old["model"] != study.author_session.MODEL or old["image"] != study.SDK
            or old["tokens"] != study.CALIBRATION.limit or old["seconds"] != study.author_session.SECONDS):
        raise ValueError("Controller changed")
    for path, digest in old["sealed"].items():
        if sha(baseline.HERE / path) != digest:
            raise ValueError(path)
    for arm, files in old["feeds"].items():
        if study.files(args.locked / arm / "feed") != files:
            raise ValueError(arm)
    records = []
    for slot, prev in zip(study.schedule(), old["records"], strict=True):
        base = args.previous / "packets" / slot["name"]
        source = starter(args.matched, slot)
        if (any(prev[k] != v for k, v in slot.items()) or study.files(base) != prev["files"]
                or sha(source) != prev["starter"] or prev["starter"] != prev["files"]["work/Search.cs"]):
            raise ValueError(slot["name"])
        with patch.object(baseline.prior, "reference", baseline.reference):
            controls = baseline.prior.controls(argparse.Namespace(output=args.previous, matched=args.matched),
                                               slot, source, prev["images"])
        if any(prev[k] != v for k, v in controls.items()):
            raise ValueError("Control drift")
        target = args.output / "packets" / slot["name"]
        if prepare:
            shutil.copytree(base, target)
            if slot["arm"] == "Cohesive":
                annotate(target / "work/Search.csproj")
        expected = dict(prev["files"])
        if slot["arm"] == "Cohesive":
            from tempfile import TemporaryDirectory
            with TemporaryDirectory() as folder:
                project = Path(folder) / "Search.csproj"
                shutil.copyfile(base / "work/Search.csproj", project)
                annotate(project)
                expected["work/Search.csproj"] = sha(project)
        if study.files(target) != expected:
            raise ValueError(slot["name"])
        records.append(dict(prev, files=expected))
    sealed = ("index_study.py", "index.md", "docs.txt", "protocol.md", "../manifest.json", "../counts_study.py")
    return dict(old, records=records, previous=sha(parent), sealed={k: sha(HERE / k) for k in sealed})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "validate", "live", "grade", "export"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    with (patch.object(original, "HERE", HERE), patch.object(original, "manifest", manifest),
          patch.object(original, "checks", checks), patch.object(original, "starter", starter)):
        original.run(parser.parse_args())
