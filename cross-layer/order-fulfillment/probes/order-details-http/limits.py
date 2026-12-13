"""Exercise the shipped byte-boundary fixtures outside the performance trial."""

import argparse
import hashlib
import json
import runpy
from pathlib import Path

from cohesive_evals.evidence import dump
from cohesive_evals.order_details.fixture import application, services


def verify(conditions, output, engine):
    """Check identical bytes for both endpoints at the limit and rejection one byte over."""
    output.mkdir()
    contract = runpy.run_path(str(conditions / "conventional/tests/contract_tests.py"))
    cases = contract["BYTE_CASES"]
    ids = {order for order, _, _ in cases}
    seed = contract["SEED"]
    rows = [r for r in seed["reservations"] if r["orderId"] in ids]
    skus = {r["sku"] for r in rows}
    seed_path = output / "limits.json"
    dump(
        seed_path,
        {
            "orders": [r for r in seed["orders"] if r["id"] in ids],
            "inventory": [r for r in seed["inventory"] if r["sku"] in skus],
            "reservations": rows,
        },
    )
    observations = {}
    for label in services(conditions):
        with application(
            conditions / label, output / label, seed_path, engine, False
        ) as (conn, _, version):
            for order, endpoint, target in cases:
                conn.request("GET", f"/orders/{order}/{endpoint}")
                reply = conn.getresponse()
                body = reply.read()
                if target == 1_000_000:
                    valid = reply.status == 200 and len(body) == target
                else:
                    valid = reply.status == 422 and json.loads(body) == {
                        "code": "ReadResultTooLarge"
                    }
                observed = {
                    "status": reply.status,
                    "length": len(body),
                    "sha256": hashlib.sha256(body).hexdigest(),
                }
                if not valid or observations.setdefault(order, observed) != observed:
                    raise ValueError(f"Public read limit mismatch for {label}, {order}")
    dump(
        output / "checked.json",
        {
            "labels": services(conditions),
            "engine": engine,
            "version": version,
            "observations": observations,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("conditions", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--engine", choices=("native", "pglite"), default="native")
    args = parser.parse_args()
    verify(args.conditions.resolve(), args.output.resolve(), args.engine)
