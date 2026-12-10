"""Run every planted defect on the actual domain and retain bounded traces for matched, reproducible grading."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from panel import PANEL, plant
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"remainder"))
from offline_release import execute_paths, workload


def qualify(work,arm,output):
    """Prove the original matches the independent lifecycle and produce at least one real witness per defect."""
    paths,expected=workload()
    baseline=execute_paths(work,arm,paths)
    if expected!=baseline:
        raise ValueError("Starting domain disagrees with the independent lifecycle")
    evidence={}
    for name in PANEL:
        with TemporaryDirectory() as root:
            sandbox=Path(root)/"work"
            shutil.copytree(work,sandbox,ignore=shutil.ignore_patterns("bin","obj"))
            plant(sandbox,arm,name)
            actual=execute_paths(sandbox,arm,paths)
        mismatches=[i for i,(a,b) in enumerate(zip(baseline,actual,strict=True)) if a!=b]
        if not mismatches:
            raise ValueError(f"Ineffective mutation: {name}")
        first=mismatches[0]
        evidence[name]=dict(witness=paths[first],expected=expected[first],observed=actual[first],affectedPaths=len(mismatches),
            traceSha256=hashlib.sha256(json.dumps(actual,sort_keys=True).encode()).hexdigest())
    output.write_text(json.dumps(dict(arm=arm,paths=len(paths),steps=sum(map(len,paths)),mutations=evidence),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work",type=Path)
    parser.add_argument("arm")
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    qualify(args.work.resolve(),args.arm,args.output.resolve())
