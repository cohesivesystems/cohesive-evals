"""Replay selected #421 suites serially on separate restores without changing official evidence."""
import csv
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "publication-defaults-421"))
import defaults
from participant_tests import replay


def counters(output):
    """Return the stock reader counters or fail on missing or ambiguous observations."""
    row, = re.findall(r"Table = picking_stock, Sequential = (\d+), Index = (\d+), Total = (\d+)", output)
    sequential, index, total = map(int, row)
    if sequential + index != total:
        raise ValueError("Inconsistent stock counters")
    return dict(sequential=sequential, index=index, total=total)


def diagnose(root, dest):
    """Compare four preparation modes against the recorded reference, isolating setup failures."""
    if defaults.read_json(root / "pins.json") != defaults.read_json(defaults.HERE / "pins.json"):
        raise ValueError("Wrong archive")
    dest.mkdir(parents=True, exist_ok=True)
    rows = []
    for slot in (0, 8, 5, 9):
        item = list(defaults.schedule())[slot]
        folder = root / item["condition"]
        work = folder / "runs" / item["id"] / "work"
        args = ("--integration",) if slot == 8 else ()
        for mode in ("restore", "analyze", "vacuum", "vacuum-analyze"):
            path = dest / f"{slot}-{mode}.json"
            if path.exists():
                row = defaults.read_json(path)
                if row["slot"] != slot or row["preparation"] != mode:
                    raise ValueError("Replay evidence mismatch")
                rows.append(row)
                continue
            result = replay(folder, str(item["repeat"]), work=work, pass_dll=False,
                            extra_args=args, preparation=mode)
            output = result.stdout + result.stderr
            (dest / f"{slot}-{mode}.log").write_text(output)
            if result.returncode and "Scan budget exceeded" not in output:
                raise ValueError(f"Unexpected replay failure in {slot} {mode}. Inspect private log.")
            row = dict(slot=slot, preparation=mode, exit=result.returncode, **counters(output))
            defaults.record(path, row)
            print(row, flush=True)
            rows.append(row)
    for row in rows:
        log = dest / f"{row['slot']}-{row['preparation']}.log"
        output = log.read_text()
        if bool(row["exit"]) != ("Scan budget exceeded" in output):
            raise ValueError("Unexpected replay failure or mismatched saved output")
        if any(row[key] != value for key, value in counters(output).items()):
            raise ValueError("Stock counters differ from replay output")
    with Path(__file__).with_name("restores.csv").open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    diagnose(Path(sys.argv[1]), Path(sys.argv[2]))
