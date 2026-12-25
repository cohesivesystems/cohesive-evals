"""Probe the I6 application's upgrade boundaries on disposable copies. This is not an I7 grade."""

import argparse
import json
from pathlib import Path
import secrets
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "partner-corrections"))
import qualify_corrections as prior
from cohesive_evals.evidence import sha
from cohesive_evals.harness.sandbox import files
from grade_release import command, serve

STATUS = '.Field(x => x.Status, "Status")'
HELD = '.Field(x => x.ShippingHold, "Held", name: "held")'
INDENT = "\n            "
EDITS = {
    "label": ("FulfillmentBackend.cs", STATUS, STATUS.replace('"Status"', '"Phase"'), None),
    "command": ("PartnerOrders.cs", 'id: "intake/accept", revision: "2"',
                'id: "intake/accept", revision: "3"', "Incompatible or expired feed checkpoint."),
    "layout": ("FulfillmentBackend.cs", STATUS + INDENT + HELD, HELD + INDENT + STATUS,
               "Incompatible audit layout or trigger"),
}


def receipts(db):
    """Compare all progress and issue rows on this small PostgreSQL fixture across a failed upgrade."""
    return prior.intake.scalar(db, """
        SELECT jsonb_build_object(
            'progress', (SELECT jsonb_agg(r ORDER BY scope, revision) FROM cohesive_ingestion_receipts r),
            'issues', (SELECT jsonb_agg(i ORDER BY scope, record_id, revision) FROM cohesive_ingestion_issues i))
    """)


def exercise(work, snapshot, digest, tokens, *, capture=None, expected=None):
    """Run one variant. Require the exact host diagnostic, or real source progress on a positive control."""
    with prior.intake.compiled_host(work, environment=tokens | prior.formats.SECOND) as (host, build):
        if build.returncode:
            raise RuntimeError("Unexpected build failure: " + (build.stdout + build.stderr)[-1000:])
        with prior.intake.carried_database(host, snapshot, digest, final_dump=capture) as db, prior.site(host) as provider:
            if expected is None:
                with serve(host):
                    index = 1 if capture else 2
                    rows = prior.checks.await_idle(host, provider, "original", index)
                    prior.checks.formats.check_source("original", rows, "cartons", index, 0)
                    if capture:
                        prior.checks.await_idle(host, provider, "pinned", 2, gate=1)
                return "resumed"
            before = receipts(db)
            try:
                with serve(host):
                    # Startup may admit HTTP while the background service is still binding.
                    command(host, "sh", "-c",
                            'for i in $(seq 1 80); do grep -Fq "$1" /tmp/web.log && break; sleep .1; done',
                            "probe", expected)
            except RuntimeError as error:
                if "Host readiness failed" not in str(error):
                    raise
            log = command(host, "cat", "/tmp/web.log").stdout
            if expected not in log or prior.checks.trace(provider):
                raise RuntimeError("Expected a specific failure before polling: " + log[-1200:])
            if receipts(db) != before:
                raise RuntimeError("Failed upgrade changed ingestion receipts")
            return expected


def main():
    """Check the sealed I6 source and create one new checkpoint for all three upgrade attempts."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("i6", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    work = args.i6.resolve() / "reference"
    evidence = json.loads((args.i6 / "results.json").read_bytes())
    if evidence["kind"] != "passed" or evidence["store"] != "postgres":
        raise ValueError("Expected successful I6 Cohesive qualification")
    pinned = json.loads((prior.HERE / "cohesive-results.json").read_bytes())
    if evidence["sdk"] != prior.MANIFEST or evidence["application"] != pinned["application"]:
        raise ValueError("Expected the I6 SDK and application pin")
    if files(work / prior.updates.PROJECT) != evidence["application"]:
        raise ValueError("Changed I6 reference")
    output = args.output.resolve()
    output.mkdir(parents=True)
    snapshot = output / "pinned.dump"
    tokens = {key: secrets.token_hex(20) for key in ("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot", "partner_a", "partner_b")}
    print("original", exercise(work, args.i6 / "i5.dump", evidence["opening"], tokens, capture=snapshot), flush=True)
    digest = sha(snapshot)
    for name, edit in EDITS.items():
        variant = prior.intake.activity.variant(work, output, name, EDITS)
        print(name, exercise(variant, snapshot, digest, tokens, expected=edit[-1]), flush=True)


if __name__ == "__main__":
    main()
