"""Reconcile private diagnosis seals, author counters and hidden grades before publication."""
import json
import shutil

from cohesive_evals.evidence import dump, read_json, sha
from collect_defects import phase
from evidence import build_activity, scope
from repair_study import check_files, verdict
from symptoms import diagnose
from variants import HERE


def collect(args, record, destination):
    """Bind one pre-edit answer and final application to the exact scored source."""
    name = record["name"]
    packet = args.output/"packets"/name
    live = args.output/"live"/name
    initial = packet/"work/Search.cs"
    check_files(packet,live/"work",True)
    seal = read_json(live/"seal.json")
    if seal != dict(initial=sha(initial),diagnosis=sha(live/"diagnosis/events.jsonl")):
        raise ValueError(name)
    first, review, answers = phase(live/"diagnosis")
    if first["stop"] != "completed":
        raise ValueError("Incomplete diagnosis "+name)
    answer = answers[0] if len(answers) == 1 else ""
    detection = diagnose(answer,record["lines"])
    findings = json.loads(answer)["findings"] if detection["status"] == "scored" else None
    last, repair, _ = phase(live/"repair",first)
    for key, usage in (("diagnosis",review),("repair",repair)):
        usage.update(build_activity(live/key))
        usage.pop("cleanPreviewOutputs",None)
    final = args.output/"final"/name/"submission.cs"
    grade = read_json(final.parent.parent/"grades"/name/"grade.json")
    if (sha(final) != sha(live/"work/Search.cs") or grade["source"] != sha(final)
            or read_json(final.parent/"receipt.json") != dict(name=name,source=sha(final))
            or grade["name"] != name or grade["calibration"] or "diagnosticProbe" in grade
            or any(grade[k] != record[k] for k in ("scorer","images"))
            or review["charged"]+repair["charged"] != last["budget"]["charged"]):
        raise ValueError(name)
    shutil.copyfile(final,destination/(name+".cs"))
    return dict(name=name,seal=seal,findings=findings,detection=detection,review=review,repair=repair,
                source=sha(final),scope=scope(initial,final),grade=verdict(grade),stop=last["stop"],
                seconds=last["elapsedSeconds"],charged=last["budget"]["charged"])


def export(args):
    """Archive graded sources and structured evidence only after all identities reconcile."""
    path = HERE/"manifest.json"
    destination = args.output/"results"
    destination.mkdir(exist_ok=True)
    rows = [collect(args,row,destination) for row in read_json(path)["records"]]
    dump(destination/"results.json",dict(manifest=sha(path),runs=rows))
