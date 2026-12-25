"""Run the actual development command on isolated #353 copies and controlled edits."""
import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from cohesive_evals.evidence import dump, read_json
from export_trial import DATA, ORDER, PRIOR, apply, tool_digest
from grade_release import command, compiled_host
from study import IMAGE

# Keep each original distinct from its edited counterfactual. The second approval failure
# masks the guarded lookup until the application explicitly handles transition refusal.
CASES = {slot: (slot, ()) for slot in ORDER}
CASES.update({
    "reservation": ("1-source", ("reservation",)),
    "handle": ("2-source", ("handle",)),
    "order": ("2-source", ("handle", "order")),
})


def evaluate(work):
    """Keep build failures separate and verify that a failed check cannot publish a snapshot."""
    with compiled_host(work, environment={"ConnectionStrings__Orders": ""}, image=IMAGE) as (host, build):
        if build.returncode:
            return dict(build="failed", diagnostic=next(
                line.strip() for line in (build.stdout + build.stderr).splitlines() if ": error " in line))
        snapshot = "artifacts/development.json"
        before = command(host, "sha256sum", snapshot).stdout
        result = command(host, "dotnet", "run", "--project", "Development", "--", "/tmp/work", check=False)
        after = command(host, "sha256sum", snapshot).stdout
        prefix = "cohesive.check/v1 "
        reports = [json.loads(line.removeprefix(prefix)) for line in result.stdout.splitlines()
                   if line.startswith(prefix)]
        if len(reports) != 1:
            raise RuntimeError((result.stdout + result.stderr)[-1500:])
        return dict(build="passed", exit=result.returncode, refreshed=before != after, checks=reports[0])


def run(prior, output, cases):
    """Verify each frozen tree before applying only the preflight wiring and named controls."""
    rows = {r["slot"]: r for r in read_json(PRIOR / "results.json")}
    output.mkdir(exist_ok=True, parents=True)
    for name in cases:
        slot, edits = CASES[name]
        source = prior / "candidates" / slot
        if tool_digest(source) != rows[slot]["tree"]:
            raise ValueError(f"Wrong submitted tree for {slot}")
        with TemporaryDirectory() as tmp:
            work = Path(tmp) / "copy"
            shutil.copytree(source, work)
            apply(work, DATA / "starter.patch")
            for edit in edits:
                apply(work, DATA / "controls" / f"{edit}.patch")
            result = evaluate(work)
            dump(output / f"{name}.json", result)
            print(name, result.get("exit", "build"), [r["code"] for r in result.get("checks", [])], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("cases", nargs="*")
    args = parser.parse_args()
    run(args.prior, args.output, args.cases or CASES)
