"""Check first divergence on executable partial solutions with passing backfills."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from pathlib import Path
import sys

from cohesive_evals.evidence import dump, read_json
from labels import evaluate, replace
from study import seal

FAULTS = [
    ("missing-insert","Cohesive","EV-16-2","=> view.ApplyAsync(before, after);",
     "=> before is null && after is DispatchLabel ? Task.CompletedTask : view.ApplyAsync(before, after);"),
    ("missing-delete","Conventional","EV-16-3","if ((after ?? before) is Load",
     "if (before is DispatchLabel && after is null) return Task.CompletedTask;\n        if ((after ?? before) is Load"),
    ("hidden-owner","Conventional","EV-16-2",'"where s.dispatch_label_id=$1" + VisibleStops;',
     '"where s.dispatch_label_id=$1";'),
    ("missing-retarget","Cohesive","EV-16-4","=> view.ApplyAsync(before, after);",
     "=> after is Stop { DispatchLabelId: not null } ? Task.CompletedTask : view.ApplyAsync(before, after);")
]


def check(args, fault):
    """Mutate one reviewed adapter and require the expected named behavior failure."""
    name, arm, expected, before, after = fault
    root = args.output/"faults"
    text = (args.output/"controls"/("reference-"+arm+".cs")).read_text()
    source = root/(name+".cs")
    source.write_text(replace(text,before,after))
    seal(source, root/name, name)
    evaluate(args, root, dict(name=name, arm=arm, stage=14))
    grade = read_json(root/"grades"/name/"grade.json")
    if grade["kind"] != "behavior" or grade["verdicts"]["failed"] != expected:
        raise ValueError(name)
    return dict(name=name,arm=arm,source=grade["source"],failed=expected,reason=grade["verdicts"]["reason"])


if __name__ == "__main__":
    options = SimpleNamespace(**dict(zip(("locked","matrix","output"),map(Path,sys.argv[1:]),strict=True)))
    (options.output/"faults").mkdir()
    with ThreadPoolExecutor(max_workers=2) as pool:
        dump(options.output/"faults.json",list(pool.map(lambda fault: check(options,fault), FAULTS)))
