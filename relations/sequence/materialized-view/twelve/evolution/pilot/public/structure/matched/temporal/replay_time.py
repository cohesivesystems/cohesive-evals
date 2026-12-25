"""Regrade blocked checkpoints with a typed temporal owner observer, keeping frozen scores intact."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
from evaluate import project
from study import seal
from temporal import HERE, checks, qualify17, repair_study
from time_study import validate
from visibility import replace

TEMPORAL = r'''            case [string[] labels, string, int take, long[] times]
                when labels.Length is 1 or 2 && labels.Length == times.Length &&
                Regex.IsMatch(text, @"\bunnest\s*\(\s*\$1::text\[\]\s*,\s*\$4::bigint\[\]\s*\)") &&
                OrderedPage(text, 2, 3):
                ReverseLimits.Add(take);
                break;
'''


def instrument(work, *args):
    """Patch only the copied observer after verifying the original scorer inputs."""
    project(work, *args)
    path = work/"Probe.cs"
    anchor = "            case [string[] x, string, int take, string[] y]"
    path.write_text(replace(path.read_text(), anchor, TEMPORAL+anchor))


def replay(args):
    """Run every unsupported source once, associating identical checkpoints by digest."""
    validate(args)
    root = args.output/"diagnostic"
    root.mkdir()
    groups = {}
    for record in read_json(HERE/"manifest.json")["records"]:
        name = record["name"]
        for phase in ("draft", "final"):
            folder = args.output/phase
            grade = read_json(folder/"grades"/name/"grade.json")
            if grade["kind"] != "unsupported":
                continue
            source = folder/name/"submission.cs"
            digest = sha(source)
            if digest != grade["source"] or any(grade[k] != record[k] for k in ("scorer","images")):
                raise ValueError((name,phase))
            key = (record["arm"], digest)
            groups.setdefault(key, []).append((record,phase,source))

    def one(group):
        """Replay the same program and fixtures with the extra array case and record the full prefix."""
        record, phase, source = group[0]
        name = record["name"]+"-"+phase
        seal(source,root/name,name)
        qualify17.evaluate(args,root,dict(record,name=name))
        grade = read_json(root/"grades"/name/"grade.json")
        if any(grade[k] != record[k] for k in ("scorer","images")) or grade["source"] != sha(source):
            raise ValueError(name)
        return dict(checkpoints=[r["name"]+"-"+p for r,p,_ in group], source=sha(source),
                    outcome=repair_study.verdict(grade))

    with patch.object(qualify17,"project",instrument), ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(one,groups.values()))
    dump(root/"replay.json",dict(manifest=sha(HERE/"manifest.json"),script=sha(Path(__file__)),rows=rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matched","locked","matrix","binary","previous","output"):
        parser.add_argument(key,type=Path)
    with checks():
        replay(parser.parse_args())
