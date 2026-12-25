"""Interrupt a real Cohesive I6-to-I7 checkpoint migration without releasing any new pages."""

import argparse
import json
from pathlib import Path
import secrets

from qualify_overrides import HERE, MANIFEST, checks, formats, intake, prior, updates
from audit_upgrade import receipts
from cohesive_evals.evidence import sha
from cohesive_evals.harness.sandbox import files
from grade_release import serve


def exercise(host, db, site):
    """Use the original POST scope alone. Require all receipts and issues to survive both kills."""
    recovery = checks.recovery
    before = json.loads(receipts(db))
    with recovery.interrupt(db, formats.recovery.PROGRESS["postgres"], "TRUE"):
        with serve(host):
            recovery.wait_for_commit(db)
            checks.require("migration/early-poll", checks.trace(site), [])
            checks.require("migration/uncommitted", json.loads(receipts(db)), before)
            recovery.stop(host)
    checks.require("migration/rollback", json.loads(receipts(db)), before)

    with serve(host):
        rows = checks.await_idle(host, site, "migration", 0)
        checks.formats.check_source("migration", rows, "cartons", 0, 0)
        after = json.loads(receipts(db))
        checks.require("migration/issues", after["issues"], before["issues"])
        old = before["progress"]
        new = after["progress"]
        checks.require("migration/preserved", all(row in new for row in old), True)
        added = [row for row in new if row not in old]
        checks.require("migration/append", len(added), 1)
        # Five confirmed carton pages precede the migration. The other partner owns one.
        scopes = {row["scope"] for row in old if row["revision"] == 5}
        checks.require("migration/scope", scopes == {added[0]["scope"]}, True)
        checks.require("migration/revision", added[0]["revision"], 6)
        recovery.stop(host)
    start = len(checks.trace(site))
    with serve(host):
        rows = checks.await_idle(host, site, "reopen", 0, start)
        checks.formats.check_source("reopen", rows, "cartons", 0, 0)
        checks.require("migration/once", json.loads(receipts(db)), after)
    return dict(kind="passed", kills=2, priorReceipts=len(old), appended=len(added), issues=len(after["issues"]))


def main():
    """Require the sealed I7 reference and its opening snapshot, then print bounded evidence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    root = parser.parse_args().output.resolve()
    report = json.loads((root / "results.json").read_bytes())
    work = root / "reference"
    if report["kind"] != "passed" or report["store"] != "postgres" or report["sdk"] != MANIFEST:
        raise ValueError("Expected a passing Cohesive I7 run")
    if report["application"] != files(work / updates.PROJECT):
        raise ValueError("Unexpected application")
    tokens = {name: secrets.token_hex(20) for name in ("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot", "partner_a", "partner_b")}
    with intake.compiled_host(work, environment=tokens | formats.SECOND) as (host, build):
        if build.returncode:
            raise RuntimeError("Migration probe build failed: " + (build.stdout + build.stderr)[-1200:])
        with intake.carried_database(host, root / "i6.dump", report["opening"]) as db, \
                prior.external_service(host, HERE / "amendments.py", 8586, modules=(formats.HERE / "cartons.py",)) as site:
            result = exercise(host, db, site)
    print(json.dumps(dict(result, qualification=sha(root / "results.json"), probe=sha(Path(__file__))), indent=2))


if __name__ == "__main__":
    main()
