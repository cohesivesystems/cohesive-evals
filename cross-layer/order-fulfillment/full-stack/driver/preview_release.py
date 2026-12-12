"""Check each shipping fixture before applying its private partial-release reference."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from author_database import POSTGRES_ENV, carried_database, seed_for
from grade_release import command, compiled_host, exercise, http, serve
from cohesive_evals.runtimes import node
from participant import files

ROOT = Path(__file__).resolve().parents[2]
CAMPAIGN = ROOT / "campaigns/typescript-preview-01/campaign.json"
NODE = node("dist/server.js", "/opt/preview/node_modules")


def baseline(name):
    """Check the inherited order before and after a rejected shipment and restart."""
    expected = dict(id="legacy", status="Packed", held=True, remaining=3)
    failures = []
    for attempt in range(2):
        with serve(name, runtime=NODE):
            if http(name) != (200, expected):
                failures.append(f"open-{attempt}")
            if http(name, "ship", 1)[0] != 409:
                failures.append(f"held-{attempt}")
            if http(name) != (200, expected):
                failures.append(f"unchanged-{attempt}")
    return dict(kind="behavioral" if failures else "passed", failures=failures)


def rehearse(work, image, seed, *, reference):
    """Build offline, run visible tests and check one stage on a fresh restore."""
    with compiled_host(work, image=image, runtime=NODE, environment=POSTGRES_ENV) as (name, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-2400:])
        tests = command(name, "node", "--test", "tests/shipping.test.js", check=False)
        if tests.returncode:
            return dict(kind="fixture-test", detail=(tests.stdout + tests.stderr)[-2400:])
        with carried_database(name, *seed):
            if reference:
                return exercise(name, ["--migrate"], runtime=NODE)
            return baseline(name)


def replay(stack, seed, result):
    """Record the clean input manifest and only patch a disposable, passing copy."""
    source = ROOT / "conditions" / stack
    image = subprocess.check_output(["docker", "build", "-q", str(source)], text=True).strip()
    result["image"] = image
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory).resolve() / "work"
        shutil.copytree(source, work, ignore=shutil.ignore_patterns("dist", "node_modules"))
        result["source"] = files(work)
        result["baseline"] = rehearse(work, image, seed, reference=False)
        if result["baseline"]["kind"] != "passed":
            result["kind"] = "baseline"
            return
        reference = ROOT / "full-stack/partial-release/references" / stack
        result["reference"] = files(reference)
        subprocess.run(["git", "apply", str(reference / "solution.patch")], cwd=work, check=True)
        result.update(rehearse(work, image, seed, reference=True))


def main():
    """Write one record per configured stack and return nonzero for any failed replay."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output
    campaign = json.loads(CAMPAIGN.read_text())
    output.mkdir(parents=True, exist_ok=False)
    seed = seed_for(campaign["seed"])
    failed = False
    for stack in campaign["conditions"]:
        result = dict(stack=stack, seed=seed[1])
        try:
            replay(stack, seed, result)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            result.update(kind="setup", detail=str(error))
        (output / f"{stack}.json").write_text(json.dumps(result, indent=2) + "\n")
        print(stack, result["kind"], len(result.get("passed", [])), result.get("detail", ""), flush=True)
        failed |= result["kind"] != "passed"
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
