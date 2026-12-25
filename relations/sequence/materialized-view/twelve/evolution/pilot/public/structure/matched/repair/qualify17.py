"""Run the extended database checks against sealed review inputs and submitted repairs."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.runtime import capture
from evaluate import project, grade, checks, SDK
import labels
import visibility
from study import seal
from variants import ARMS, CASES, variant, HERE

IDS = tuple(checks(14)) + ("EV-17-0","EV-17-1","EV-17-2") + labels.EXTRA


def evaluate(args, root, slot):
    """Check application identity and execute the inherited driver plus masked refreshes."""
    name, arm = slot["name"], slot["arm"]
    source = root/name/"submission.cs"
    if read_json(source.parent/"receipt.json") != dict(name=name,source=sha(source)):
        raise ValueError(name)
    output = root/"grades"/name
    output.mkdir(parents=True)
    with ExitStack() as stack:
        work = Path(stack.enter_context(TemporaryDirectory()))
        project(work,args.locked/(arm+"14")/"work",args.matrix,dict(slot,stage=14),source)
        visibility.extend(work)
        labels.extend(work)
        visibility.fixture(work)
        path = work/"Program.cs"
        anchor = "    passed.Add(check);\n    Console.WriteLine"
        # Assert ownership before the inherited display checks can short-circuit grading.
        start = '    Next("EV-15-1");'
        text = visibility.replace(path.read_text(),start,(HERE/"Probe17.cs.txt").read_text()+"\n"+start)
        path.write_text(visibility.replace(text,anchor,(labels.HERE/"Labels.cs.txt").read_text()+anchor))
        images = {image:capture("docker","image","inspect",image,"--format","{{.Id}}")
                  for image in (grade.IMAGE,grade.MONGO,SDK)}
        outcome = grade.exercise(stack,work,args.locked/arm/"feed",output,arm,7,
                                 extra_checks=IDS[11:],reopen=True)
        dump(output/"grade.json",dict(name=name,source=sha(source),calibration=False,
                                      scorer=sha(path),images=images,**outcome))
        print(name,outcome["kind"],outcome.get("verdicts",{}).get("failed"),flush=True)


def qualify(args):
    """Run one fixture per unique input, independent of repetition and review policy."""
    root = args.output/"controls"
    def one(item):
        """Bind one immutable application to its check results."""
        arm,case = item
        name = arm+"-"+case
        source = root/(name+".cs")
        source.write_text(variant(args.matched,arm,case)[0])
        seal(source,root/name,name)
        evaluate(args,root,dict(arm=arm,name=name))

    root.mkdir(parents=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(one,[(a,c) for c in CASES for a in ARMS]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matched","locked","matrix","output"):
        parser.add_argument(key,type=Path)
    qualify(parser.parse_args())
