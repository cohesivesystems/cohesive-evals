"""Qualify bounded provider overlap with the original twelve-input scorer."""
import argparse
from pathlib import Path
import shutil
import sys
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE / "strategies"))
import qualify_routes as routes
from qualify_routes import gate, run

SDK = "41001b4f9b472cdce2723d05b9226ddd9db1b0f3"


def observer(mode):
    """Preserve the strategy's route checks and unpack provider batches from actual server logs."""
    source = routes.observer(mode)
    marker = "    static string Parameter(string detail, int slot)"
    source = run.replace(source, marker, (HERE / "Inputs.cs.inc").read_text() + "\n" + marker)
    loop = "foreach (var (sql, detail) in await Statements(db, session))"
    return run.replace(source, loop, """foreach (var statement in await Statements(db, session))
        foreach (var (sql, detail) in Inputs(statement.Sql, statement.Detail))""")


def comparable(events):
    """Ignore completion order only in the pooled Mongo log. Named source batches stay ordered."""
    return [dict(event, facilities=sorted(event["facilities"])) if "facilities" in event else event
            for event in events]


def qualify(mode, out):
    """Require identical keys per input, verdicts, recovery and page boundaries in both builds."""
    target = out if mode == "indexed" else out / mode
    model = target / "model"
    model.mkdir(parents=True)
    for name in ("Observe.cs.inc", "Supplement.cs.inc"):
        shutil.copy(BASE / name, model)
    source = (BASE / "Search.lean").read_text().rstrip()
    policy = routes.POLICIES[mode]
    (model / "Search.lean").write_text(source + f" (dependencies := {policy}) (concurrentReads := 4)\n")
    files = run.inputs()
    for path in (HERE / "qualify_batch.py", HERE / "Inputs.cs.inc", BASE / "strategies/qualify_routes.py",
                 BASE / "strategies/Routes.cs.inc"):
        files[str(path.relative_to(BASE.parents[4]))] = sha(path)
    bridge = observer(mode)
    original = run.stage

    def stage(folder, sdk):
        """Use the unchanged fixture with the selected width and provider-aware SQL observer."""
        with patch.object(run, "HERE", model), patch.object(run, "bridge", return_value=bridge):
            return original(folder, sdk)

    debug = target / "debug"
    with (patch.object(run, "SDK", SDK), patch.object(run, "stage", stage),
          patch.object(gate, "stage", stage), patch.object(run, "inputs", return_value=files),
          patch.object(gate, "inputs", return_value=files), patch.object(gate, "HERE", debug)):
        run.qualify(out / "sdk", debug)
        control = read_json(BASE / f"strategies/{mode}-qualification.json")["conditions"]
        data = read_json(debug / "report.json")["conditions"]
        for key in ("pages", "supplement"):
            if comparable(data[key]) != comparable(control[key]):
                raise ValueError(f"Changed acquisition trace for {key}")
        if data["cases"] != control["cases"]:
            raise ValueError("Changed verdicts")
        gate.qualify(out / "sdk", out / "release", target / "checked")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["build", "qualify", "grouped"])
    parser.add_argument("repo", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.mode == "build":
        with patch.object(routes, "SDK", SDK):
            routes.prepare(args.repo.resolve(), args.output.resolve())
    else:
        qualify("indexed" if args.mode == "qualify" else args.mode, args.output.resolve())
