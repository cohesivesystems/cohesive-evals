"""Optional PostgreSQL fault probes for the two issue writes, separate from the fixed I6 grade."""

import argparse
import json
from pathlib import Path
import secrets

from qualify_corrections import checks, formats, intake, site, updates
from cohesive_evals.evidence import sha
from cohesive_evals.harness.sandbox import files
from grade_release import serve

TABLES = {"postgres": "cohesive_ingestion_issues", "conventional": "carton_issues"}


def probe(host, db, provider, operator, store):
    """Lose an issue insert and later a resolution update. Neither may advance the page."""
    layout = intake.LAYOUTS[store]
    table = TABLES[store]
    recovery = checks.recovery

    def read(partner, number, revision):
        """Observe only public issue receipts from the operator account."""
        return checks.request(host, operator, f"/partners/{partner}/issues/ext-{number}/{revision}")

    def stock():
        """Read order, reservation and free stock counts directly from the fixture."""
        return intake.counts(db, layout)

    orders, reservations, available = stock()
    checks.require("opening/stock", available, 4)
    with serve(host):
        checks.await_idle(host, provider, "opening", 1)
        with recovery.interrupt(db, table, "TG_OP='INSERT'"):
            checks.formats.checks.fixture(provider, "touch", "/tmp/cartons-1")
            recovery.wait_for_commit(db)
            checks.require("insert/prefix", stock(), (orders + 1, reservations + 1, 3))
            checks.review("insert", read, 0, False)
            recovery.stop(host)
    first = checks.trace(provider)
    checks.require("insert/last", first[-1], ["cartons", 1, "page"])
    with serve(host):
        rows = checks.await_idle(host, provider, "insert/retry", 2, len(first))
        checks.formats.check_source("insert/retry", rows, "cartons", 1, 1)
        checks.review("insert/recovered", read, 2, False)
        checks.await_idle(host, provider, "invalid", 3, gate=2)
        with recovery.interrupt(db, table, "TG_OP='UPDATE'"):
            checks.formats.checks.fixture(provider, "touch", "/tmp/cartons-3")
            recovery.wait_for_commit(db)
            checks.require("resolve/before", stock(), (orders + 2, reservations + 2, 0))
            checks.review("resolve", read, 3, False)
            versions = checks.prior.business_versions(db, layout)
            recovery.stop(host)
    second = checks.trace(provider)
    checks.require("resolve/last", second[-1], ["cartons", 3, "page"])
    with serve(host):
        rows = checks.await_idle(host, provider, "resolve/retry", 4, len(second))
        checks.formats.check_source("resolve/retry", rows, "cartons", 3, 1)
        checks.review("resolve/recovered", read, 3, True)
        checks.require("resolve/no-rewrite", checks.prior.business_versions(db, layout), versions)
    pages = [row[1] for row in checks.trace(provider) if row[2] == "page"]
    checks.require("loss/pages", pages, [1, 1, 2, 3, 3])
    return pages


def main():
    """Restore the exact sealed I5 snapshot and I6 application without modifying qualification evidence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Successful I6 qualification directory")
    root = parser.parse_args().output.resolve()
    evidence = json.loads((root / "results.json").read_bytes())
    work = root / "reference"
    if evidence["kind"] != "passed" or evidence["application"] != files(work / updates.PROJECT):
        raise ValueError("Expected an unchanged passing I6 reference")
    tokens = {key: secrets.token_hex(20) for key in ("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot", "partner_a", "partner_b")}
    with intake.compiled_host(work, environment=tokens | formats.SECOND) as (host, build):
        if build.returncode:
            raise RuntimeError((build.stdout + build.stderr)[-1200:])
        with intake.carried_database(host, root / "i5.dump", evidence["opening"]) as db, site(host) as provider:
            pages = probe(host, db, provider, tokens["ACTIVITY_A"], evidence["store"])
    print(json.dumps(dict(kind="passed", store=evidence["store"], pages=pages,
                          qualification=sha(root / "results.json"), probe=sha(Path(__file__)))))


if __name__ == "__main__":
    main()
