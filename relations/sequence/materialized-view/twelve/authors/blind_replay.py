"""Replay all frozen submissions with a narrowly scoped reverse-scan classifier for issue 241."""
import argparse
from pathlib import Path

from blind_grade import BLIND, instrument
from evaluate import evaluate
from reader import assignment, folder_for, original
from repair_grade import EXTRA
from typescript_compare import substitute


def corrected(program):
    """Install the array-key cursor classifier on the isolated scorer copy only."""
    instrument(program)
    marker = "            if (values.FirstOrDefault() is string[] ids)"
    substitute(program.with_name("Probe.cs"), (marker, (BLIND / "Reverse.cs.txt").read_text() + marker))


def replay(arm, source, output, runtime, calibration):
    """Retain the same source, envelopes and obligations as the first grade."""
    return evaluate(arm, source, output, runtime, calibration / ("new-" + arm),
                    holdout=True, scorer=corrected, extra_checks=EXTRA)


def controls(root, runtime, calibration):
    """Contrast the frozen bounded query with an excessive limit on the same delivery."""
    source = BLIND / "1/gpt-csharp.cs"
    for name, size in (("bounded", "size"), ("oversized", "size + 1")):
        path = root / (name + ".cs")
        path.write_bytes(source.read_bytes())
        substitute(path, ("Keys(query, keys, cursor, size)", f"Keys(query, keys, cursor, {size})"))
        record = replay("csharp", path, root / name, runtime, calibration)
        print(name, record["kind"], record.get("verdicts"), flush=True)
        if name == "bounded":
            if record["kind"] != "passed":
                raise ValueError(record)
        elif (record["kind"] != "behavior" or record["verdicts"]["reason"] != "refresh bounds"):
            raise ValueError(record)


def grade_available(root, runtime, calibration, lane, count):
    """Replay completed attempts on independent lanes without modifying original evidence."""
    cells = [cell for block in assignment() for cell in block]
    for cell in cells[lane::count]:
        folder = folder_for(root, cell)
        output = folder / "replay"
        if not (folder / "grade/grade.json").exists() or (output / "grade.json").exists():
            continue
        source = folder / ("submission" + original(cell).suffix)
        grade = replay(cell["arm"], source, output, runtime, calibration)
        print(folder.relative_to(root), grade["kind"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "runtime", "calibration"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--lane", nargs=2, type=int)
    args = parser.parse_args()
    paths = args.root.resolve(), args.runtime.resolve(), args.calibration.resolve()
    if args.lane:
        grade_available(*paths, *args.lane)
    else:
        controls(*paths)
