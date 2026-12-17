"""Probe single omissions in already passing stage 12 applications outside the live cohort."""
import argparse
from pathlib import Path

from cohesive_evals.evidence import dump, read_json, sha
from seeds import original
from study import ARMS, grade, seal, starter


def variants(source, trial, arm):
    """Remove one policy decision at a time and fail closed on changed anchors."""
    if arm == "Cohesive":
        edits = {"shared": (".Where(s => !s.Cancelled)", "")}
    else:
        edits = {
            "read": ("where load_id=any($1) and not cancelled", "where load_id=any($1)"),
            "facility": ("s.load_id>$2 and not s.cancelled", "s.load_id>$2"),
            "alias": ("l.id>$2 and not s.cancelled", "l.id>$2"),
            "owner": (("null or Stop { Cancelled: true } => null,", "null => null,") if trial == 2
                      else ("        Stop { Cancelled: true } => null,\n", ""))}
    for site, (old, new) in edits.items():
        if source.count(old) != 1:
            raise ValueError(site)
        yield site, source.replace(old, new)


def probe(args):
    """Run each removal through the trusted scorer and retain the first observed barrier."""
    slots = []
    root = args.output/"omissions"
    for trial in (2, 3):
        for arm in ARMS:
            slot = dict(arm=arm, trial=trial, stage=12)
            clean = original(args.matched, slot)
            for site, text in variants(clean.read_text(), trial, arm):
                name = f"{arm}-{trial}-{site}"
                if site == "shared" and starter(args.matched, slot).read_text() != text:
                    raise ValueError("Unexpected independent change")
                slots.append(dict(**slot, name=name, site=site, clean=sha(clean)))
                path = args.output/(name+".cs")
                path.write_text(text)
                seal(path, root/name, name)
    grade(args, "omissions", slots)
    records = []
    for slot in slots:
        folder = root/"grades"/slot["name"]
        record = read_json(folder/"grade.json")
        if sha(root/slot["name"]/"submission.cs") != record["source"]:
            raise ValueError(slot)
        if record["kind"] == "runtime":
            log = (folder/"runtime.log").read_text()
            if "source row limit" not in log.lower() or "Program.cs:line 701" not in log:
                raise ValueError(slot)
            reason = "source row limit at EV-12-1"
        elif record["kind"] == "behavior":
            reason = record["verdicts"]["reason"]
        else:
            raise ValueError(slot)
        records.append(dict(**slot, source=record["source"], kind=record["kind"],
                            failed=record.get("verdicts", {}).get("failed"), reason=reason))
    dump(args.output/"omissions.json", records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matched", "locked", "matrix", "output"):
        parser.add_argument(key, type=lambda p: Path(p).resolve())
    probe(parser.parse_args())
