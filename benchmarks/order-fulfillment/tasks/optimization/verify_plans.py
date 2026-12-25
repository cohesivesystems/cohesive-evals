"""Grade public proposals, stale-input rejection and durable approval against exhaustive subset enumeration."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import subprocess
import sys

from plan_oracle import validate

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / name) for name in ("predictive", "partner-reservation")]
from verify_scores import DLL, await_value, calls, carried_database, command, compiled_host, equal, get, predictor, read, serve, sql
from verify_partner import post
from qualify import WrongObservation, http


def exercise(host, db, node, facts):
    """Check the optimum after writer changes and ensure competitive approvals commit exactly one whole plan."""
    rows = {key: dict(minutes=facts["efforts"][key], value=2 * score, scoreRevision=1)
            for key, score in facts["scores"].items()}
    initial = dict(facts["efforts"])
    rng = random.Random(120)

    def costs(values):
        """Commit all effort changes together so each proposal sees a complete input panel."""
        records = ",".join(f"('{key}',{cost})" for key, cost in values.items())
        sql(db, f"UPDATE picking_effort p SET minutes=v.cost FROM (VALUES {records}) v(id,cost) WHERE p.order_id=v.id")
        for key in rows:
            rows[key]["minutes"] = values[key]

    def propose(site="A"):
        """Allow every optimal solution and verify the candidate's input attribution."""
        status, result = post(host, f"/warehouses/{site}/picking-plans")
        equal("proposal-created", 201, status)
        equal("independent-optimum", None, validate(result, site, rows if site == "A" else {}))
        return result

    def approve(plan_id):
        """Use the public approval command so a race includes the application's transaction."""
        return post(host, f"/picking-plans/{plan_id}/approve")

    def assignments():
        """Read durable assignments and check the public field set before comparing exact membership."""
        status, items = get(host, "/warehouses/A/picking-assignments")
        equal("assignment-read", 200, status)
        equal("assignment-list", True, isinstance(items, list))
        for item in items:
            equal("assignment-fields", ["orderId", "planId"], sorted(item))
        return sorted((item["orderId"], item["planId"]) for item in items)

    with serve(host):
        equal("initially-unassigned", [], assignments())
        stock = get(host, "/inventory/widget")
        equal("unknown-plan", 404, approve("unknown")[0])
        propose("B")
        costs({k: {"P019":24, "P020":20, "P021":20}.get(k, 41) for k in initial})
        propose()
        costs({k: 25 if k in ("P020", "P023") else 41 for k in initial})
        propose()
        for _ in range(32):
            costs({k: rng.randint(1, 52) for k in initial})
            propose()
        costs(initial)
        plan = propose()
        held = plan["orders"][0]["orderId"]
        equal("hold", 200, http(host, "hold", key=held)[0])
        del rows[held]
        equal("stale-hold", (409, None), approve(plan["id"]))
        equal("all-or-nothing-hold", [], assignments())
        plan = propose()
        changed = plan["orders"][0]["orderId"]
        costs({**initial, changed: initial[changed] + 1})
        equal("stale-cost", (409, None), approve(plan["id"]))
        equal("all-or-nothing-cost", [], assignments())
        plan = propose()
        changed = plan["orders"][0]["orderId"]
        sql(db, f"INSERT INTO carrier_outlook VALUES ('{changed}',2,'2026-12-02T17:00Z','2026-12-02T17:25Z',2,false,0,7)")
        await_value("score-updated", lambda: read(host, changed), lambda r: r[0] == 200 and r[1]["scoreRevision"] == 2)
        scores = [score for req, status, score in calls(node)
                  if req["orderId"] == changed and req["revision"] == 2 and status == 200]
        equal("score-from-provider", True, bool(scores))
        rows[changed].update(value=2 * scores[-1], scoreRevision=2)
        equal("stale-score", (409, None), approve(plan["id"]))
        equal("all-or-nothing-score", [], assignments())
        pair = sorted(rows)[:2]
        costs({k: 20 if k in pair else 41 for k in initial})
        before = {k: http(host, key=k) for k in initial}
        plans = [propose()["id"], propose()["id"]]
        equal("distinct-proposal-ids", 2, len(set(plans)))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(approve, plans))
        equal("overlapping-approvals", [(200, None), (409, None)], sorted(results))
        winner = plans[results.index((200, None))]
        expected = [(k, winner) for k in pair]
        equal("exact-winning-assignments", expected, assignments())
    with serve(host):
        equal("durable-replay", (200, None), approve(winner))
        equal("durable-assignments", expected, assignments())
        for k in pair:
            del rows[k]
        propose()
        equal("retained-lifecycle", before, {k: http(host, key=k) for k in initial})
        equal("retained-stock", stock, get(host, "/inventory/widget"))
    return dict(kind="passed", randomSeed=120, randomPanels=32, candidateOrders=8,
                staleInputs=["hold", "effort", "scoreRevision"], concurrentApprovals=2, assignedOrders=pair)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("work", "archive", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--facts", type=Path)
    parser.add_argument("--sql", type=Path)
    parser.add_argument("--migration-arg", action="append")
    from cohesive_evals.oracles.protocol import grader_args, selected_backend

    args = grader_args(parser)
    manifest = json.loads((args.archive / "checkpoint.json").read_text())
    facts = json.loads(args.facts.read_text()) if args.facts else manifest
    try:
        with selected_backend(args.oracle):
            with compiled_host(args.work.resolve()) as (host, build):
                if build.returncode:
                    result = dict(kind="build", detail=(build.stdout + build.stderr)[-2200:])
                else:
                    with carried_database(host, args.archive / "database.dump", manifest["databaseSha256"]) as db, predictor(host) as node:
                        if args.sql:
                            sql(db, args.sql.read_text())
                        if args.migration_arg:
                            command(host, "dotnet", DLL, *args.migration_arg)
                        result = exercise(host, db, node, facts)
    except WrongObservation as error:
        result = error.result
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        result = dict(kind="setup", detail=str(error))
    args.output.write_text(json.dumps(result, indent=2) + "\n")
