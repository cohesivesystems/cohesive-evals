"""Recheck the single-runner Alchemy cancellation path on cold and recently interrupted handoffs."""

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import patch
from uuid import UUID

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from qualify_compensation import checks, digest, native, p1


def interrupted(work, handoff, pin):
    """Refresh one real inbox lease in a disposable restore and observe its state after grading."""
    restore = p1.v1.carried_database
    order = UUID(p1.read_json(handoff / "north.json")[0][1])
    policy = f"Orders/Fulfillment.DeliverPolicy/Reservation/{order}"
    aggregate = f"Orders/Fulfillment.ReservationAggregate/{order}"
    evidence = {}

    @contextmanager
    def recent(*args, **kwargs):
        """Keep the recorded 60-second duration. Refuse fixtures without the expected lease."""
        with restore(*args, **kwargs) as db:
            p1.v1.sql(db, f"""
                DO $$
                DECLARE started bigint := (extract(epoch FROM clock_timestamp()) * 1000)::bigint;
                BEGIN
                    UPDATE alchemy_domain_objects SET value = (started + 60000)::text, at = started
                    WHERE object = '{policy}' AND key = 'inbox-lease' AND value::bigint - at = 60000;
                    IF NOT FOUND THEN RAISE EXCEPTION 'Missing original lease'; END IF;
                END $$;
            """)
            yield db
            # Only diagnostic state depends on Alchemy internals. The HTTP and ledger oracle is unchanged.
            query = f"""
                SELECT json_build_object(
                    'remainingMs', (SELECT value::bigint - (extract(epoch FROM clock_timestamp()) * 1000)::bigint
                        FROM alchemy_domain_objects WHERE object = '{policy}' AND key = 'inbox-lease'),
                    'releaseInOutbox', EXISTS (SELECT FROM alchemy_domain_objects
                        WHERE object = '{aggregate}' AND key LIKE 'outbox:%'
                            AND value::jsonb ->> 'tag' = 'ReleaseRequested'),
                    'releaseInInbox', EXISTS (SELECT FROM alchemy_domain_objects
                        WHERE object = '{policy}' AND key LIKE 'inbox:%'
                            AND value::jsonb ->> 'tag' = 'ReleaseRequested'));
            """
            evidence.update(json.loads(subprocess.check_output(
                ["docker", "exec", db, "psql", "-U", "postgres", "-d", "orders", "-Atc", query],
                text=True, timeout=10)))

    with patch.object(p1.v1, "carried_database", recent):
        result = checks.grade(work, handoff.parent / "single", handoff, pin)
    return dict(result=result, storage=evidence)


def qualify(original, handoff, output):
    """Check the frozen control and the separate repair without modifying historical applications or grades."""
    parent = p1.read_json(HERE.parent / "alchemy-results.json")
    pin = parent["handoff"]
    if digest(original) != parent["application"] or p1.read_json(handoff / "pin.json") != pin:
        raise ValueError("Expected the original Alchemy application and handoff")
    for name, expected in parent["inputs"].items():
        if p1.sha(HERE.parent / name) != expected:
            raise ValueError("Changed qualification input " + name)
    output.mkdir(parents=True)
    work = output / "work"
    shutil.copytree(original, work)
    subprocess.run(["git", "apply", "--no-index", str(HERE / "wakeup.patch")], cwd=work, check=True)
    image = p1.read_json(HERE.parent / "../alchemy/results.json")["image"]
    with native.native(image):
        with p1.v1.compiled_host(work) as (host, build):
            native.build_tests(host, build)
        for label, app in (("control", original), ("repair", work)):
            record = interrupted(app, handoff, pin)
            p1.dump(output / (label + ".json"), record)
            print(label, record, flush=True)
            result = record["result"]
            if result["kind"] not in ("passed", "behavioral"):
                raise RuntimeError(result)
            if (record["storage"].get("remainingMs") or 0) <= 0:
                raise RuntimeError("The interrupted-worker lease did not span the run")
            if label == "control":
                control = record
                if result != p1.read_json(HERE.parent / "subjects/rechecks.json")["alchemy"]["attempts"][0]:
                    raise RuntimeError("The control did not reproduce the recorded observation")
            elif result["kind"] != "passed":
                raise RuntimeError(result)
        ordinary = checks.grade(work, handoff.parent / "single", handoff, pin)
        p1.dump(output / "ordinary.json", ordinary)
        if ordinary["kind"] != "passed":
            raise RuntimeError(ordinary)
    inputs = ["qualify_recovery.py", "wakeup.patch", "../alchemy-results.json", "../subjects/rechecks.json"]
    p1.dump(output / "results.json", dict(parent=parent["application"], application=digest(work),
            handoff=pin, control=control, repair=record, ordinary=ordinary,
            inputs={name: p1.sha(HERE / name) for name in inputs}))
    print("ordinary", ordinary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("original", "handoff", "output"):
        parser.add_argument(argument, type=Path)
    options = parser.parse_args()
    qualify(options.original.resolve(), options.handoff.resolve(), options.output.resolve())
