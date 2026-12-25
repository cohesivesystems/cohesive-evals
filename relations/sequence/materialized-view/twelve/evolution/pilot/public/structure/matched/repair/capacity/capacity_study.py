"""Repeat the frozen stage 17 schedule with corrected page capacity and explicit host guarantees."""
import argparse
import asyncio
import shutil
from hashlib import sha256
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
from visibility import replace
import labels
import qualify17
import repair_study as study

HERE = Path(__file__).resolve().parent
IDS = (*qualify17.IDS, "EV-17-3")


@contextmanager
def checks():
    """Append the wide-page oracle for this process only, leaving the archived grader intact."""
    with TemporaryDirectory() as folder:
        path = Path(folder)
        base = (labels.HERE/"Labels.cs.txt").read_text()
        (path/"Labels.cs.txt").write_text(base+(HERE/"Capacity.cs.txt").read_text())
        with (patch.object(labels, "HERE", path), patch.object(qualify17, "IDS", IDS),
              patch.object(study, "IDS", IDS)):
            yield


def negative_control(args):
    """Replay the identical application with the archived feed and demand a named capacity failure."""
    old = read_json(study.HERE/"manifest.json")
    if study.files(args.locked/"Cohesive/feed") != old["feeds"]["Cohesive"]:
        raise ValueError("Expected archived SDK")
    root = args.output/"negative"
    root.mkdir()
    source = args.output/"controls/Cohesive-clean.cs"
    study.seal(source, root/"prior", "prior")
    qualify17.evaluate(args, root, dict(name="prior", arm="Cohesive"))
    grade = read_json(root/"grades/prior/grade.json")
    current = read_json(args.output/"controls/grades/Cohesive-clean/grade.json")
    result = study.verdict(grade)
    if (result["failed"] != "EV-17-3"
            or any(grade[k] != current[k] for k in ("source", "scorer", "images"))):
        raise ValueError("Unmatched negative control")
    dump(root/"control.json", dict(source=sha(source), scorer=grade["scorer"], images=grade["images"],
                                   sdk=old["sdk"], outcome=result))


def inputs(args, prepare=False):
    """Reconstruct packets from the original sealed cohort and check every allowed difference."""
    parent = study.HERE/"manifest.json"
    old = read_json(parent)
    if old != read_json(args.previous/"packets/manifest.json"):
        raise ValueError("Original manifest changed")
    for path, digest in old["sealed"].items():
        if sha(study.HERE/path) != digest:
            raise ValueError(path)
    if (old["image"] != study.SDK or old["binary"] != sha(args.binary)
            or old["model"] != study.author_session.MODEL or old["tokens"] != study.CALIBRATION.limit
            or old["seconds"] != study.author_session.SECONDS):
        raise ValueError("Controller changed")
    feeds = {arm: study.files(args.locked/arm/"feed") for arm in study.ARMS}
    for arm, feed in feeds.items():
        before = old["feeds"][arm]
        allowed = {"lib/Cohesive.Relations.dll", "lib/Cohesive.Relations.xml",
                   "lib/Cohesive.Adapters.Postgres.dll"} if arm == "Cohesive" else set()
        if feed.keys() != before.keys() or {k for k in feed if feed[k] != before[k]} != allowed:
            raise ValueError(arm)
    records = []
    for slot, prior in zip(study.schedule(), old["records"], strict=True):
        name, arm, case = slot["name"], slot["arm"], slot["case"]
        source = args.previous/"packets"/name
        target = args.output/"packets"/name
        if study.files(source) != prior["files"] or any(prior[k] != v for k, v in slot.items()):
            raise ValueError(name)
        control = arm+"-"+case
        grade = read_json(args.output/"controls/grades"/control/"grade.json")
        baseline = study.verdict(grade)
        if (grade["name"] != control or grade["images"] != prior["images"]
                or grade["source"] != prior["files"]["work/Search.cs"]
                or baseline["kind"] != prior["baseline"]["kind"] or baseline["failed"] != study.CASES[case]):
            raise ValueError(control)
        anchor = "## 1. Paged backfill"
        prompt = replace((source/"prompt.md").read_text(), anchor, (HERE/"host.md").read_text()+"\n"+anchor)
        edits = {"prompt.md": prompt}
        if arm == "Cohesive":
            guide = "work/SDK.md"
            previous = ("`SourceRows` limits both matching rows per table and rows per derived path.\n"
                        "Two baskets referencing one store can produce two Store path rows.\n")
            edits[guide] = replace((source/guide).read_text(), previous, (HERE/"limits.md").read_text())
        if prepare:
            shutil.copytree(source, target)
            for path, text in edits.items():
                (target/path).write_text(text)
        expected = dict(prior["files"])
        expected.update({path: sha256(text.encode()).hexdigest() for path, text in edits.items()})
        if study.files(target) != expected:
            raise ValueError(name)
        records.append(dict(prior, files=expected, baseline=baseline, scorer=grade["scorer"]))
    control = read_json(HERE/"control.json")
    clean = next(row for row in records if row["arm"] == "Cohesive" and row["case"] == "clean")
    if (control["sdk"] != old["sdk"] or control["source"] != clean["files"]["work/Search.cs"]
            or control["scorer"] != clean["scorer"] or control["images"] != clean["images"]
            or control["outcome"]["failed"] != "EV-17-3" or control["outcome"]["passed"] != 50):
        raise ValueError("Missing prior SDK failure")
    sealed = ("control.json", "Capacity.cs.txt", "host.md", "limits.md", "capacity_study.py", "protocol.md",
              "../repair_results.py")
    return dict(old, parent=sha(parent), records=records, feeds=feeds, sdk="0447e4c8b6c34ae941047a7231e0eb54dbb2cdc5",
                sealed={key: sha(HERE/key) for key in sealed})


def validate(args):
    """Reject drift before sending packets, grading or exporting results."""
    manifest = read_json(HERE/"manifest.json")
    if manifest != read_json(args.output/"packets/manifest.json") or manifest != inputs(args):
        raise ValueError("Capacity cohort changed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("qualify", "negative", "prepare", "validate", "live", "grade", "export"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with checks():
        if args.action == "qualify":
            qualify17.qualify(args)
        elif args.action == "negative":
            negative_control(args)
        elif args.action == "prepare":
            dump(args.output/"packets/manifest.json", inputs(args, True))
        else:
            validate(args)
            if args.action == "live":
                asyncio.run(study.live(args))
            elif args.action == "grade":
                slots = list(study.schedule())
                for index in range(0, len(slots), 2):
                    study.grade_pair(args, slots[index:index+2])
            elif args.action == "export":
                import repair_results
                with patch.object(repair_results, "HERE", HERE):
                    repair_results.export(args)
