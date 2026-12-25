"""Execute the stock Assurance selector and score its frozen paths with independent product expectations."""
import argparse
import json
from pathlib import Path

from grade_suite import HERE,grade
from reference_suite import build
from simulation import verify


def replay(work,arm,output):
    """Allow the SDK to choose paths with default search and label those paths using only the independent oracle."""
    selection=verify(work,HERE/"SelectSuite.cs",application=True)
    paths={f"sdk-{i}":path for i,path in enumerate(selection["paths"],1)}
    expected=build(paths)
    suite_file=output/"sdk-suite.json"
    suite_file.write_text(json.dumps(expected,indent=2)+"\n")
    result=grade(work,arm,suite_file)
    (output/"sdk-replay.json").write_text(json.dumps(dict(selection=selection,grade=result),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work",type=Path)
    parser.add_argument("arm")
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    replay(args.work.resolve(),args.arm,args.output.resolve())
