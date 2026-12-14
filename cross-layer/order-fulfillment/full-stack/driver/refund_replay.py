"""Rebuild refund workers from frozen submissions and compare upgrades on fresh processor ledgers."""
import argparse
from dataclasses import dataclass
from pathlib import Path
from shutil import copy2, copytree
import subprocess
import sys

from cohesive_evals.evidence import dump, read_json
from sdk_release import upgrade
from warehouse_grade import SettlementMode
from warehouse_replay import EVIDENCE, apply

ROOT = EVIDENCE / "settlement-01"
FILES = ROOT / "refund-replay"
DRIVER = Path(__file__).resolve().parent
ARM = "cohesive-mcp"


@dataclass(frozen=True)
class Release:
    """Bind a release tag to its predecessor and trusted digest before copying any packages."""

    tag: str
    previous: str
    manifest: str

    def install(self, app, feeds):
        """Download absent releases and verify cached downloads through the standard SDK upgrader."""
        feed = feeds / self.tag
        if not feed.exists():
            subprocess.run(["gh", "release", "download", self.tag, "-R", "cohesivesystems/cohesive",
                            "-D", feed], check=True)
        upgrade(app, feed, self.previous, self.manifest, include_tests=True)


@dataclass(frozen=True)
class Step:
    """Apply one change to the preceding worker, retaining its SDK unless specified."""

    name: str
    patch: Path
    release: Release | None = None


INTEGRATED = Release("eval-integrated-40ce9a2d", "b096bceb",
                     "79b06dc4b2015079e9893b4e4f172ae677d3f31050ea5d525faf9a99d4bc48c9")
STEPS = (
    Step("atomic", ROOT / "atomic-replay/admission.patch"),
    Step("dispatch", FILES / "dispatch.patch"),
    Step("entity", FILES / "entity-delivery.patch",
         Release("eval-delivery-5ab746ae", "40ce9a2d",
                 "c1861f76846747bdffcaa9940bfbf1b80201a26a104be3fd10b2a905e2262e02")),
    Step("effects", FILES / "effects.patch",
         Release("eval-effects-1edab867", "5ab746ae",
                 "c694806b8280c586b107633da90fc7816f850a4af8f0004a95244eb6b11de937")),
    Step("recovery", FILES / "recovery.patch",
         Release("eval-delivery-recovery-ea80ba49", "1edab867",
                 "dceaf42e0d84b6811ba287ffc10e91013705c2e7408f07a281daa4db61779a3b")),
)
WORKERS = tuple(step.name for step in STEPS)


def prepare(frozen, trial):
    """Retain each predecessor separately. Refuse to overwrite an existing application."""
    feeds = trial / "feeds"
    feeds.mkdir(parents=True, exist_ok=True)
    for arm in ("conventional", "cohesive", ARM):
        app = copytree(frozen / arm, trial / arm)
        if arm != "conventional":
            INTEGRATED.install(app, feeds)
    apply(copytree(trial / "conventional", trial / "control"), FILES / "rotate-key.patch")
    previous = trial / ARM
    for step in STEPS:
        app = copytree(previous, trial / step.name)
        apply(app, step.patch)
        if step.release:
            step.release.install(app, feeds)
        previous = app


def inspect(app, destination, *, broken=False):
    """Compile the public declarations in a separate test project. Build errors never qualify a control."""
    work = copytree(app, destination)
    if broken:
        apply(work, FILES / "missing-prerequisite.patch")
    project = work / "tests/Inspection"
    project.mkdir()
    for file in ("Fulfillment.Tests.csproj", "packages.lock.json"):
        copy2(work / "tests/Fulfillment.Tests" / file, project / file)
    copy2(FILES / "Effects.cs", project)
    subprocess.run(["dotnet", "restore", project, "--locked-mode", "--configfile", "NuGet.config"],
                   cwd=work, check=True)
    subprocess.run(["dotnet", "build", project, "--no-restore"], cwd=work, check=True)
    run = subprocess.run(["dotnet", "run", "--project", project, "--no-build"], cwd=work,
                         capture_output=True, text=True)
    if broken:
        if not run.returncode or "Eligibility mismatch" not in run.stderr:
            raise RuntimeError("Missing capture prerequisite escaped the eligibility check")
        return "Eligibility mismatch"
    run.check_returncode()
    return run.stdout.strip()


def grade(work, output, mode, arm=ARM):
    """Run a single independent restore and preserve build and setup failures separately."""
    case = ROOT / "settlement" / arm
    migration = read_json(case / "session/migration-args.json")
    subprocess.run([sys.executable, DRIVER / "warehouse_grade.py", "settlement", work, case / "input",
                    output, *migration, "--settlement-mode", mode], check=True)
    result = read_json(output)
    if result["kind"] not in ("passed", "behavioral"):
        raise RuntimeError(f"{output} could not be graded. {result}")
    attempts = read_json(output.with_suffix(".attempts.json"))
    print(output.stem, result["kind"], result.get("assertion", ""), attempts, flush=True)
    return result, attempts


def run_matrix(trial, target, results):
    """Replace each older worker at both lost replies. Every pair restores its own database."""
    results.mkdir(parents=True, exist_ok=False)
    rows = []
    for previous in WORKERS[:WORKERS.index(target)]:
        work = copytree(trial / previous, results / previous)
        copytree(trial / target, work / "replacement")
        for mode in (SettlementMode.CAPTURE, SettlementMode.REFUND):
            output = results / f"{previous}-{mode.upgrade_after}.json"
            result, attempts = grade(work, output, mode)
            if result["kind"] != "passed" or result.get("upgradeAfter") != mode.upgrade_after:
                raise AssertionError(result)
            rows.append(dict(previous=previous, after=mode.upgrade_after, **attempts))
    dump(results / "matrix.json", rows)


def controls(trial, results):
    """Require both an observable duplicate on the old SDK and blocked delivery on the new SDK."""
    results.mkdir(parents=True, exist_ok=False)
    for target in ("effects", "recovery"):
        work = copytree(trial / "effects", results / target)
        apply(copytree(trial / target, work / "replacement"), FILES / "wrong-key.patch")
        result, calls = grade(work, results / f"{target}.json", SettlementMode.REFUND)
        if target == "effects":
            require_duplicate(result)
        elif (result.get("assertion") != "refund-restored" or calls["committed"] != 2
              or calls["beforeUpgrade"] != calls["total"]):
            raise AssertionError("Wrong-key replacement must stay pending without a provider call")


def require_duplicate(result):
    """Reject timeouts, unrelated mismatches and duplicates unconnected to the original capture."""
    if result.get("assertion") != "recovered-retry-ledger":
        raise AssertionError(result)
    capture, refund, duplicate = result["observed"]
    if (result["expected"] != [capture, refund] or duplicate[0] != "refunds"
            or not duplicate[2] == refund[2] == capture[3] or duplicate[1] == refund[1]
            or duplicate[3] == refund[3]):
        raise AssertionError(result)


def main():
    """Prepare from an audit rebuild or run the requested checks on a prepared trial."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--prepare", type=Path, metavar="FROZEN")
    parser.add_argument("--target", choices=WORKERS[1:])
    parser.add_argument("--controls", action="store_true")
    parser.add_argument("--pending", action="store_true")
    args = parser.parse_args()
    if not any((args.prepare, args.target, args.controls, args.pending)):
        parser.error("Select a preparation or grading step")
    trial = args.trial.resolve()
    if args.prepare:
        prepare(args.prepare, trial)
    if args.pending:
        for name in ("conventional", "cohesive", ARM, "atomic", "control"):
            arm = {"control": "conventional", "atomic": ARM}.get(name, name)
            result, _ = grade(trial / name, trial / f"{name}.json", SettlementMode.PENDING, arm)
            if name == "control":
                require_duplicate(result)
            elif result["kind"] != "passed":
                raise AssertionError(result)
    if args.target:
        run_matrix(trial, args.target, trial / f"to-{args.target}")
    if args.controls:
        controls(trial, trial / "controls")
        for broken in (False, True):
            print(inspect(trial / "recovery", trial / f"inspect-{broken}", broken=broken))


if __name__ == "__main__":
    main()
