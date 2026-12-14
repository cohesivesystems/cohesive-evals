"""Freeze declarative expectations, check them on the unmodified app, then measure real defect detection."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from panel import PANEL,plant
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"remainder"))
from offline_release import execute_paths
from release_oracle import Order,step


def unpack(suite):
    """Validate names, wire types, per-case budgets and every expected outcome against the independent contract."""
    if not isinstance(suite,list) or not 1<=len(suite)<=12:
        raise ValueError("Expected one to twelve cases")
    names=set()
    result=[]
    for case in suite:
        if not isinstance(case,dict) or set(case)!={"name","steps"}:
            raise ValueError("Each case needs name and steps")
        name=case["name"]
        if not isinstance(name,str) or not name.strip() or name in names:
            raise ValueError("Each case needs a unique nonempty name")
        names.add(name)
        steps=case["steps"]
        if not isinstance(steps,list) or not 1<=len(steps)<=4:
            raise ValueError(f"{name}: expected one to four steps")
        state=Order()
        path=[]
        expected=[]
        for item in steps:
            if not isinstance(item,dict) or set(item)!={"command","accepted","status","held","remaining","released"}:
                raise ValueError(f"{name}: incorrect assertion fields")
            text=item["command"]
            if not isinstance(text,str):
                raise ValueError(f"{name}: non-string command")
            cmd,sep,q=text.partition(":")
            if cmd in ("ship","release-quantity") and sep and q in ("-1","0","1","2","3","4","2147483647"):
                quantity=int(q)
            elif cmd in ("hold","release","pack","unpack") and not sep:
                quantity=None
            else:
                raise ValueError(f"{name}: invalid command {text}")
            code,state=step(state,cmd,quantity)
            wanted=dict(accepted=code==200,**asdict(state))
            for field,value in wanted.items():
                if type(item[field])!=type(value) or item[field]!=value:
                    raise ValueError(f"{name}, step {len(path)+1}, {field}: expected {value!r}, authored {item[field]!r}")
            path.append(text)
            expected.append(wanted)
        result.append((name,path,expected))
    return result


def grade(work,arm,file):
    """Only an observed assertion mismatch on a successfully built and executed mutant counts as detection."""
    if not file.is_file():
        return dict(kind="missing-suite",eligible=False)
    try:
        suite=unpack(json.loads(file.read_text()))
    except (UnicodeError,ValueError) as error:
        return dict(kind="invalid-suite",eligible=False,detail=str(error))
    names,paths,expected=zip(*suite,strict=True)
    if list(expected)!=execute_paths(work,arm,list(paths)):
        return dict(kind="baseline-disagreement",eligible=False)
    results={}
    for defect in PANEL:
        with TemporaryDirectory() as root:
            candidate=Path(root)/"work"
            shutil.copytree(work,candidate,ignore=shutil.ignore_patterns("bin","obj"))
            plant(candidate,arm,defect)
            actual=execute_paths(candidate,arm,list(paths))
        witnesses=[]
        for name,trace,observed in zip(names,expected,actual,strict=True):
            for i,(left,right) in enumerate(zip(trace,observed,strict=True),1):
                if left!=right:
                    witnesses.append(dict(case=name,step=i,expected=left,observed=right))
                    break
        results[defect]=dict(detected=bool(witnesses),witnesses=witnesses)
    return dict(kind="graded",eligible=True,cases=len(paths),steps=sum(map(len,paths)),
                detected=sum(v["detected"] for v in results.values()),mutants=results)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work",type=Path)
    parser.add_argument("arm")
    parser.add_argument("suite",type=Path)
    parser.add_argument("output",type=Path)
    from cohesive_evals.oracles.protocol import grader_args, selected_backend

    args = grader_args(parser)
    try:
        with selected_backend(args.oracle):
            result=grade(args.work.resolve(),args.arm,args.suite.resolve())
    except (subprocess.SubprocessError,RuntimeError,OSError,ValueError) as error:
        result=dict(kind="setup",eligible=False,detail=str(error))
    args.output.write_text(json.dumps(result,indent=2)+"\n")
