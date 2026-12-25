"""Resume an interrupted C5 transfer across a real SDK and application replacement."""

import argparse
from dataclasses import replace
from pathlib import Path
import shutil
import tempfile

from qualify_bindings import (
    CASES, GATEWAY, HERE, c2, c4, check, dump, prior, read_json, receivers, require,
)
from grade_release import command


# The existing grader kills the application PID. Replace the shell with dotnet so that
# the held request cannot stay alive in a child process. Each timeline has a new marker.
LAUNCH = """
marker=$1
shift
if [ ! -e "$marker" ]; then
    echo old > "$marker"
    exec dotnet "previous/$1" "$2" "$3"
fi
echo new >> "$marker"
exec dotnet "$@"
"""


def qualify(root, previous, current, out):
    """Build both sealed trees in an isolated copy and check three old/new/new timelines."""
    pin = c4.inputs(root, "cohesive")
    parent = read_json(HERE / "durable/results.json")["references"]["cohesive"]
    source = c2.parent.digest(current / "reference")
    if c2.parent.digest(previous / "reference") != parent["source"]:
        raise ValueError("Mismatched original Process application")
    keys = read_json(c2.HERE.parent / "results.json")["references"]["cohesive"]["repeat"]["handoff"]["keys"]
    grade = dict(parent=parent["source"], source=source, transfers={}, launches={})
    with tempfile.TemporaryDirectory(dir=out) as scratch:
        work = Path(scratch) / "workspace"
        shutil.copytree(current / "reference", work)
        shutil.copytree(previous / "reference", work / "previous")
        with c2.compiled(work, "cohesive") as (host, runtime, tokens):
            build = command(host, "sh", "-ec", 'cd previous && exec "$@"', "old", *runtime.build, check=False)
            if build.returncode:
                raise c2.parent.BuildFailure((build.stdout + build.stderr)[-1400:])
            executable, dll = runtime.program
            if executable != "dotnet" or len(runtime.listen) != 2:
                raise ValueError("Expected the C5 .NET launch contract")
            for label, case in CASES.items():
                if not case.hold:
                    continue
                marker = f"/tmp/start-{label}"
                program = ("env", "TRANSFER_URL=" + GATEWAY, "sh", "-ec", LAUNCH, "switch", marker, dll)
                app = host, replace(runtime, program=program), tokens
                restore = c2.parent.carried_database(host, root / "r9.dump", pin["runs"]["9"]["archive"])
                with restore as db, receivers(host) as (sink, gateway):
                    grade["transfers"][label] = check(app, db, sink, gateway, "cohesive", keys, label)
                launches = command(host, "cat", marker).stdout.splitlines()
                require("upgrade/binaries", launches, ["old", "new", "new"])
                grade["launches"][label] = launches
                dump(out / "progress.json", grade)
    return dict(grade, kind="passed")


def main():
    """Report compilation and fixture failures separately from observed behavior."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "previous", "current", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    result = dict(kind="setup")
    try:
        result = qualify(args.root, args.previous, args.current, args.out)
    except c2.parent.BuildFailure as error:
        result = dict(kind="build", detail=str(error))
    except c2.i7.prior.WrongObservation as error:
        result = error.result
    finally:
        dump(args.out / "result.json", result)
        print(result["kind"], result.get("assertion", ""))
    raise SystemExit(result["kind"] != "passed")


if __name__ == "__main__":
    main()
