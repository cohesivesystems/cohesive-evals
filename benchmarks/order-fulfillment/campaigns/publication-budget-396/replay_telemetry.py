"""Replay only the submitted task tests in a fresh fixture, separately from official grades."""
from pathlib import Path
import subprocess
import sys

import matched
from matched import CS, HERE, read_json, sha
from checkpoint import NODE, POSTGRES_ENV, carried_database, command, compiled_host, record, sql

sys.path.insert(0, str(HERE.parent / "publication-context-375"))
from participant_tests import replay


def changed_tests(work, starter):
    """Identify new or changed Node test entry points, excluding inherited unrelated tests."""
    for file in sorted((work / "tests").rglob("*")):
        if file.suffix not in {".js", ".cjs", ".mjs", ".ts"} or not file.is_file():
            continue
        relative = file.relative_to(work)
        prior = starter / relative
        if not prior.exists() or sha(file) != sha(prior):
            yield str(relative)


def node_tests(folder, arm, work, tests):
    """Build offline and run the original Node tests against an independently restored database."""
    parent = folder / "stages" / arm / "evidence" / arm
    prior = read_json(parent / "checkpoint.json")
    environment = dict(POSTGRES_ENV, HOME="/tmp", npm_config_offline="true")
    with compiled_host(work, runtime=NODE, image=prior["image"], environment=environment) as (host, build):
        build.check_returncode()
        with carried_database(host, parent / "database.dump", prior["databaseSha256"]) as db:
            sql(db, "VACUUM ANALYZE;")
            return command(host, "node", "--test", *tests, check=False, timeout=100)


def check(root, slot, pass_dll=False, integration=False, *, campaign=matched):
    """Record one unmodified replay or a distinct missing/build outcome. Propagate setup errors."""
    entry = list(campaign.schedule())[slot]
    subdir, arm = campaign.ARMS[entry["condition"]]
    folder = root / subdir
    saved = folder / "frozen" / entry["id"]
    metrics = read_json(saved / "metrics.json")
    if metrics["kind"] == "build":
        return "build"
    work = folder / "runs" / entry["id"] / "work"
    if arm == CS:
        # A standalone role inspection executable is not a test project.
        projects = [path for path in (work / "tests").rglob("*.csproj")
                    if path.name != "DbProbe.csproj"]
        if not projects:
            return "missing"
        project, = projects
        args = ("--integration",) if integration else ()
        result = replay(folder, str(entry["repeat"]), work=work, pass_dll=pass_dll,
                        project=project, extra_args=args)
    else:
        tests = list(changed_tests(work, folder / "trees" / arm / "work"))
        if not tests:
            return "missing"
        result = node_tests(folder, arm, work, tests)
    (root / f"tests-{slot}.log").write_text(result.stdout + result.stderr)
    if "error NU" in result.stdout + result.stderr:
        return "test-restore"
    if "error CS" in result.stdout + result.stderr:
        return "test-build"
    return "passed" if result.returncode == 0 else "failed"


def run_replays(root, slots, campaign=matched):
    """Replay named slots against the campaign's frozen workspaces without replacing earlier outcomes."""
    for value in slots:
        slot = int(value.split(":")[0])
        path = root / f"tests-{slot}.json"
        if path.exists():
            continue
        dll = value.endswith(":dll")
        integration = value.endswith(":integration")
        try:
            outcome = check(root, slot, dll, integration, campaign=campaign)
        except subprocess.TimeoutExpired:
            outcome = "timeout"
        record(path, dict(slot=slot, outcome=outcome, dll=dll, integration=integration))
        print(slot, outcome, flush=True)


if __name__ == "__main__":
    run_replays(Path(sys.argv[1]), sys.argv[2:])
