"""Rebuild refund workers from frozen submissions and compare upgrades on fresh processor ledgers."""
import argparse
from dataclasses import dataclass
from pathlib import Path
from shutil import copy2, copytree
import subprocess
import json
import os
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from cohesive_evals.evidence import dump, read_json
from sdk_release import upgrade
from author_database import POSTGRES_ENV, carried_database
from grade_release import DLL, PROJECT, command, compiled_host
from reservation_partner import Movement
from warehouse_grade import SettlementMode, main as run_grade
from warehouse_replay import EVIDENCE, apply

ROOT = EVIDENCE / "settlement-01"
FILES = ROOT / "refund-replay"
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
         Release("eval-delivery-isolation-6d792c0b", "1edab867",
                 "fb941d6567a97b7744eacbfb071bc620b5f36f406e39bd3ae69e74e6281ccd9a")),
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
    verify_backfill(trial / "recovery")
    copy2(FILES / "pin-original-keys.sql", trial / "recovery" / PROJECT)


def verify_backfill(app):
    """Require the frozen SQL to match the original reviewed routes before staging any mutation."""
    with TemporaryDirectory() as directory:
        work = copytree(app, Path(directory) / "export")
        subprocess.run(["dotnet", "restore", PROJECT, "--locked-mode", "--configfile", "NuGet.config"],
                       cwd=work, check=True)
        subprocess.run(["dotnet", "build", PROJECT, "--no-restore"], cwd=work, check=True)
        run = subprocess.run(["dotnet", DLL, "--export-delivery-backfill"], cwd=work, check=True,
                             env={**os.environ, "ConnectionStrings__Orders": "Host=localhost"},
                             capture_output=True, text=True)
        if run.stdout.strip() != (FILES / "pin-original-keys.sql").read_text().strip():
            raise ValueError("The predecessor no longer reproduces the reviewed key backfill")


def inspection_run(work):
    """Compile the application's internal model with the oracle in a separate offline executable."""
    project = work / "tests/Inspection"
    project.mkdir()
    copy2(FILES / "Effects.cs", project)
    # Reuse the app's analyzer and dependency versions, and Assurance from its test project.
    app = ElementTree.parse(work / PROJECT / "Fulfillment.Application.csproj")
    tests = ElementTree.parse(work / "tests/Fulfillment.Tests/Fulfillment.Tests.csproj")
    assurance = tests.find(".//PackageReference[@Include='Cohesive.Transitions.Assurance']")
    if assurance is None:
        raise ValueError("Missing Assurance test dependency")
    group = ElementTree.SubElement(app.getroot(), "ItemGroup")
    group.append(assurance)
    ElementTree.SubElement(group, "Compile", Include=f"../../{PROJECT}/*.cs", Exclude=f"../../{PROJECT}/Program.cs")
    app.write(project / "Inspection.csproj")
    subprocess.run(["dotnet", "restore", project, "--configfile", "NuGet.config"], cwd=work, check=True)
    subprocess.run(["dotnet", "build", project, "--no-restore"], cwd=work, check=True)
    return subprocess.run(["dotnet", "run", "--project", project, "--no-build"], cwd=work,
                          capture_output=True, text=True)


def check_effects(app, destination):
    """Require the clean model to match the independent eligibility and receipt table."""
    run = inspection_run(copytree(app, destination))
    run.check_returncode()
    print(run.stdout.strip())


def check_missing_guard(app, destination):
    """Only the named eligibility mismatch qualifies the missing prerequisite."""
    work = copytree(app, destination)
    apply(work, FILES / "missing-prerequisite.patch")
    run = inspection_run(work)
    if not run.returncode or "Eligibility mismatch" not in run.stderr:
        raise RuntimeError("Missing capture prerequisite escaped the eligibility check")
    print("Eligibility mismatch")


def inspect_delivery(host, order_id):
    """Read operator evidence after shutdown. This command never starts the hosted worker."""
    result = command(host, "dotnet", DLL, "--inspect-delivery", order_id)
    state = json.loads(result.stdout)
    if not isinstance(state, dict):
        raise ValueError("Expected an existing delivery row")
    return state


def grade(work, output, mode, arm=ARM, *, observer=None):
    """Run a single independent restore and preserve build and setup failures separately."""
    case = ROOT / "settlement" / arm
    migration = read_json(case / "session/migration-args.json")
    run_grade(["settlement", str(work), str(case / "input"), str(output), *migration,
               "--settlement-mode", mode], settlement_observer=observer)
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


def check_missing_key(app, destination):
    """Run only the migration on a damaged disposable schema. Require a specific refusal and a safe retry."""
    from rollback import scalar, sql

    archive = ROOT / "settlement" / ARM / "input"
    seed = read_json(archive / "checkpoint.json")
    with compiled_host(app, image=seed["authorImage"], environment=POSTGRES_ENV) as (host, build):
        if build.returncode:
            raise RuntimeError("Migration control build failed: " + (build.stdout + build.stderr)[-1200:])
        with carried_database(host, archive / "database.dump", seed["databaseSha256"]) as pg:
            command(host, "dotnet", DLL, "--migrate-only")
            # These are synthetic pending rows. No payment processor or delivery worker runs here.
            sql(pg, """
                ALTER TABLE cohesive_payment_settlements ALTER COLUMN capture_key DROP NOT NULL;
                INSERT INTO cohesive_payment_settlements
                    (order_id, partition_key, authorization_reference, capture_key, refund_key)
                SELECT order_id, partition_key, 'fixture',
                       CASE WHEN state = 'Authorized' THEN NULL ELSE 'capture-' || order_id END,
                       'refund-' || order_id
                FROM cohesive_payment_authorizations;
            """)
            counts = "SELECT count(*), count(capture_key), count(delivery_key) FROM cohesive_payment_settlements"
            if scalar(pg, counts) != "2|1|0":
                raise RuntimeError("Expected two pending fixture rows with one missing capture key")
            failed = command(host, "dotnet", DLL, "--migrate-only", check=False)
            reason = "Reconcile missing original settlement keys before starting delivery."
            if not failed.returncode or reason not in failed.stderr + failed.stdout:
                raise AssertionError(("missing-key-refusal", failed.returncode, failed.stderr[-1000:]))
            if scalar(pg, counts) != "2|1|0":
                raise AssertionError("partial-key-backfill")
            sql(pg, """
                UPDATE cohesive_payment_settlements SET capture_key = 'capture-' || order_id
                WHERE capture_key IS NULL;
                ALTER TABLE cohesive_payment_settlements ALTER COLUMN capture_key SET NOT NULL;
            """)
            pinned = []
            for _ in range(2):
                command(host, "dotnet", DLL, "--migrate-only")
                pinned.append(int(scalar(pg, """
                    SELECT count(*) FROM cohesive_payment_settlements
                    WHERE delivery_key = 'capture-' || order_id AND delivery_attempts = 0
                """)))
            if pinned != [2, 2]:
                raise AssertionError(("repaired-key-backfill", pinned))
            dump(destination, dict(refusal=reason, pinnedAtRefusal=0, pinnedAfterRepair=pinned))


def controls(trial, results):
    """Require both an observable duplicate on the old SDK and blocked delivery on the new SDK."""
    results.mkdir(parents=True, exist_ok=False)
    for target in ("effects", "recovery"):
        work = copytree(trial / "effects", results / target)
        apply(copytree(trial / target, work / "replacement"), FILES / "wrong-key.patch")
        observer = inspect_delivery if target == "recovery" else None
        result, calls = grade(work, results / f"{target}.json", SettlementMode.REFUND, observer=observer)
        if target == "effects":
            require_duplicate(result)
        else:
            require_parked(result, calls)


def require_parked(result, calls):
    """Require a durable attempted mismatch. An idle worker with the same ledger must fail."""
    expected = dict(Attempts=1, Parked=True, Eligible=True, HasPinnedKey=True, KeyMatches=False)
    if (result.get("kind") != "behavioral" or result.get("assertion") != "refund-restored"
            or calls["committed"] != 2 or calls["beforeUpgrade"] != calls["total"]
            or calls.get("delivery") != expected):
        raise AssertionError((result, calls))


def require_duplicate(result):
    """Reject timeouts, unrelated mismatches and duplicates unconnected to the original capture."""
    if result.get("assertion") != "recovered-retry-ledger":
        raise AssertionError(result)
    capture, refund, duplicate = (Movement(*row) for row in result["observed"])
    if (result["expected"] != result["observed"][:2] or capture.operation != "captures"
            or refund.operation != "refunds" or duplicate.operation != "refunds"
            or not duplicate.source == refund.source == capture.reference or duplicate.key == refund.key
            or duplicate.reference == refund.reference):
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
        check_missing_key(trial / "recovery", trial / "controls" / "missing-key.json")
        check_effects(trial / "recovery", trial / "inspection")
        check_missing_guard(trial / "recovery", trial / "missing-guard")


if __name__ == "__main__":
    main()
