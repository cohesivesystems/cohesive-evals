"""Regrade an isolated page-size edit without changing either registered outcome."""
import argparse
from pathlib import Path

from cohesive_evals.evidence import dump, read_json, sha
from qualify17 import evaluate
from repair_study import verdict
from study import seal
from visibility import replace


def replay(args, name):
    """Require the original failing application, then restore only the host page size."""
    source = args.final/(name+".cs")
    original = next(r for r in read_json(args.final/"results.json")["runs"] if r["name"] == name)
    if original["source"] != sha(source) or original["grade"]["failed"] != "EV-09-2":
        raise ValueError(name)
    modified = args.output/source.name
    modified.write_text(replace(source.read_text(),"Math.Min(size, "+{"review-45":"SourceRows","review-48":"100"}.get(name,"SourceRowLimit")+")","size"))
    seal(modified,args.output/name,name)
    evaluate(args,args.output,dict(name=name,arm="Cohesive"))
    grade = read_json(args.output/"grades"/name/"grade.json")
    return dict(name=name,original=sha(source),changed=sha(modified),outcome=verdict(grade))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("locked","matrix","final","output"):
        parser.add_argument(key,type=Path)
    options = parser.parse_args()
    options.output.mkdir()
    dump(options.output/"replay.json",[replay(options,n) for n in ("review-04","review-43","review-45","review-48")])
