"""Replay H2 with the published SDK on the original H1 applications and independent ledger."""

import argparse
import json
from pathlib import Path
import secrets
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from qualify_recovery import h1
from activity_checks import request
from checks import require
from grade import WrongObservation, carried_database, compiled_host, serve
from grade_release import command
from postgres_fixture import PostgresFixture
from recovery_checks import edit, exercise
from rollback import scalar, sql
from sdk_release import upgrade

MANIFEST = "17a8d51b7071a7fa91ecf3563e35f7589ef7b7ae5e5ea121234b2faf1b8beb97"
DLL = h1.history.DLL


def prepare(prior, out, store, feed):
    """Apply only the operator and runtime overlays. Keep the original dependencies for earlier hosts."""
    source = prior / "reference"
    work = out / "replay"
    shutil.copytree(source, work)
    h1.history.overlay(work, HERE / f"{store}.patch")
    h1.history.overlay(work, HERE / "operator.patch")
    if store == "cosmos":
        h1.history.overlay(work, HERE / "observer.patch")
        shutil.copy(HERE / "RecoveryFixture.cs", work / h1.history.PROJECT)
        shutil.copytree(source / h1.history.PROJECT, work / "h1" / h1.history.PROJECT)
    upgrade(work, feed, "845e9890", MANIFEST)
    for file in (source / "packages").glob("*.845e9890.nupkg"):
        shutil.copy(file, work / "packages")
    return work


class SdkFixture:
    """Use storage-native fixture operations only for observation, faults and deliberate loss."""

    def __init__(self, host, db=None):
        """Bind a fresh Cosmos container or a PostgreSQL restore."""
        self.host = host
        self.db = db
        self.pg = PostgresFixture(db, "postgres", "stream") if db else None
        self.positions = []

    def versions(self):
        """Fingerprint all persisted versions including pending work and receipts."""
        return self.pg.versions() if self.pg else h1.cosmos_versions(self.host)

    def interrupt(self):
        """Require the inherited deferred failure or last-operation Cosmos conflict."""
        return self.pg.interrupt() if self.pg else h1.activity.cosmos_interrupt(self.host)

    def inspect(self, mode):
        """Run the isolated Cosmos evaluator without routing through the application."""
        return command(self.host, "dotnet", DLL, "inspect-fixture", mode, timeout=60).stdout

    def state(self):
        """Compare complete private rows separately from every other row and its version."""
        if not self.pg:
            return json.loads(self.inspect("state").splitlines()[-1])
        rows = self.pg.state()
        positions = scalar(self.db, """
            SELECT subject || '/' || position FROM cohesive_orders__recovery
            WHERE scope='local' AND subject IN ('legacy','sample') ORDER BY subject, position
            """).splitlines()
        count = scalar(self.db, """
            SELECT count(*) FROM cohesive_orders WHERE partition_key='local'
              AND order_id IN ('legacy','sample') AND private_note LIKE 'private-%'
            """)
        return dict(count=int(count), privateState=rows[0] if len(rows) == 2 else None,
                    other=rows[-1], positions=positions)

    def lose(self):
        """Remove the same two projections, leaving all recovery inputs untouched."""
        if self.pg:
            self.pg.lose()
        else:
            self.inspect("lose")

    def repair(self, *, check=True):
        """Give the offline operator only the target IDs. Legacy is deliberately processed first."""
        return command(self.host, "dotnet", DLL, "repair", "legacy", "sample", check=check, timeout=60)

    def lose_and_repair(self, cycle):
        """Check private fields, public revision independence and zero writes on repeated repair."""
        expected = self.state()
        positions = ["legacy/1"] + (["legacy/2"] if cycle == "second" else [])
        positions.extend(["sample/1", "sample/2", "sample/3"])
        require(cycle + "/positions", expected["positions"], positions)
        require(cycle + "/private", expected["count"], 2)
        self.positions.append(positions)
        self.lose()
        absent = self.state()
        require(cycle + "/loss", (absent["count"], absent["other"] == expected["other"]), (0, True))
        require(cycle + "/restore", self.repair().stdout.strip().splitlines()[-1], "2")
        require(cycle + "/complete-state", self.state() == expected, True)
        before = self.versions()
        require(cycle + "/repeat", self.repair().stdout.strip().splitlines()[-1], "0")
        require(cycle + "/zero-writes", self.versions() == before, True)

    def gap(self):
        """An interior gap in sample must prevent even the intact legacy projection from returning."""
        self.lose()
        if self.pg:
            sql(self.db, """BEGIN; SET LOCAL session_replication_role=replica;
                DELETE FROM cohesive_orders__recovery WHERE scope='local' AND subject='sample' AND position=2;
                COMMIT;""")
            reason = "Incomplete recovery stream"
        else:
            self.inspect("gap")
            reason = "Missing recovery stream or interior gap"
        before = self.versions()
        failure = self.repair(check=False)
        if not failure.returncode or reason not in failure.stderr + failure.stdout:
            raise RuntimeError("Expected a specific recovery failure: " + failure.stderr[:600])
        require("gap/atomic", (self.state()["count"], self.versions() == before), (0, True))


def run(fixture, tokens):
    """Apply the unchanged public ledger, then corrupt only the disposable final stream."""
    result = exercise(fixture.host, tokens, fixture)
    fixture.gap()
    return dict(result, positions=fixture.positions, gapRejected=True)


def cosmos(host, tokens, prior):
    """Recreate the H1 facts with real A1, A2 and H1 binaries before enrolling the new SDK."""
    command(host, *h1.PREVIOUS.build, timeout=120)
    command(host, "dotnet", "build", "h1/" + str(h1.history.PROJECT), "-m:1", "-p:RestoreLockedMode=true", timeout=120)
    opening = prior / "a1/opening.dump"
    with h1.restore(host, "cosmos", opening, h1.sha(opening)):
        with serve(host, dll="previous/" + DLL):
            require("prior/grant", edit(host, tokens[0], "sample", "release-quantity", 1)[0], 200)
            require("prior/bystander", request(host, tokens[0], "/orders", post=True)[0], 201)
        with serve(host, dll="h1/" + DLL):
            for key, revision, allowance in (("sample", 2, 2), ("legacy", 0, 1)):
                status, view = request(host, tokens[1], f"/orders/{key}/revisions/{revision}")
                require("prior/" + key, (status, view["released"]), (200, allowance))
        return run(SdkFixture(host), tokens)


def main():
    """Verify the lineage, build the overlay and distinguish setup, build and behavioral failures."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", type=Path)
    parser.add_argument("feed", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--checkpoint", type=Path, help="PostgreSQL H2 checkpoint.dump")
    args = parser.parse_args()
    prior = args.prior.resolve()
    old = json.loads((prior / "results.json").read_text())
    store = old["store"]
    if store not in ("postgres", "cosmos") or bool(args.checkpoint) != (store == "postgres"):
        parser.error("Expected a Cohesive parent and a checkpoint only for PostgreSQL")
    pinned = json.loads((h1.HERE / f"{store}-results.json").read_text())
    for key in ("sdk", "runner", "oracle", "inputs", "previousProject", "results"):
        if old.get(key) != pinned.get(key):
            parser.error("Parent mismatch for " + key)
    opening = prior / "a1/opening.dump"
    snapshot = prior / "inherited.dump" if store == "postgres" else opening
    if old["snapshot"] != h1.sha(snapshot) or old["retained"]["kind"] != "passed":
        parser.error("Parent archive or inherited qualification is invalid")
    if old["sdk"] != h1.activity.MANIFEST or old["results"]["reference"]["kind"] != "passed":
        parser.error("Unqualified H1 parent")
    out = args.output.resolve()
    out.mkdir(parents=True)
    tokens = [secrets.token_hex(20) for _ in range(3)]
    environment = dict(zip(("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot"), tokens))
    report = dict(store=store, manifest=MANIFEST, runner=h1.sha(Path(__file__)),
                  parent=h1.sha(prior / "results.json"), oracle=h1.sha(HERE.parent / "recovery_checks.py"),
                  inputs={p.name: h1.sha(p) for p in HERE.iterdir() if p.suffix in (".patch", ".cs")})
    try:
        work = prepare(prior, out, store, args.feed.resolve())
        report["application"] = h1.files(work / h1.history.PROJECT)
        with compiled_host(work, environment=environment) as (host, build):
            if build.returncode:
                report["kind"] = "build"
                raise RuntimeError("Build failed: " + (build.stdout + build.stderr)[-1800:])
            if store == "postgres":
                path = args.checkpoint.resolve()
                origin = json.loads((path.parent / "results.json").read_text())
                if origin["parent"] != report["parent"] or origin["store"] != store:
                    raise ValueError("H2 checkpoint does not belong to this H1 parent")
                report["checkpoint"] = origin["checkpoint"]
                with carried_database(host, path, report["checkpoint"]) as db:
                    report["result"] = run(SdkFixture(host, db), tokens)
            else:
                report["emulator"] = h1.history.EMULATOR
                report["result"] = cosmos(host, tokens, prior)
        h1.dump(out / "results.json", report)
        print(report["result"], flush=True)
        revisions = h1.run(work, store, snapshot, old["snapshot"])
        report["historical"] = revisions
        if revisions["kind"] != "passed":
            report["kind"] = revisions["kind"]
            raise RuntimeError("Inherited revision checks failed")
        activity = h1.activity.run(work, opening, snapshot, old["snapshot"], True, store)
        report["activity"] = activity
        if activity["kind"] != "passed":
            report["kind"] = activity["kind"]
            raise RuntimeError("Inherited activity checks failed")
        report["kind"] = "passed"
    except WrongObservation as error:
        report["result"] = error.result
        print(error.result)
        raise
    except Exception as error:
        report.setdefault("kind", "setup")
        report["error"] = type(error).__name__
        raise
    finally:
        h1.dump(out / "results.json", report)
    print("Inherited checks passed", flush=True)


if __name__ == "__main__":
    main()
