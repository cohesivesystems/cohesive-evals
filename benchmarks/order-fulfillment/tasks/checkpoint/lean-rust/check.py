"""Require a passing lifecycle checkpoint and its own full durability regression on the same build."""
import argparse
from importlib import import_module
from pathlib import Path
import runpy
import sys

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import run

lifecycle = import_module("benchmarks.order-fulfillment.tasks.checkpoint.lean-rust.lifecycle")
contract = import_module("benchmarks.order-fulfillment.tasks.checkpoint.lifecycle_checks")
prepare = import_module("benchmarks.order-fulfillment.durability.lean-rust.prepare")
qualify = import_module("benchmarks.order-fulfillment.durability.lean-rust.qualify")
CASE, HERE = lifecycle.CASE, lifecycle.HERE
REPO = CASE.parents[1]

PACKING = CASE / "evolution/packed/packing_checks.py"
GRAPH = CASE / "graph-v1.json"
REFERENCES = [HERE.parent / "evidence-v1" / (arm + "-invariants") / "report.json"
              for arm in ("conventional", "cohesive")]


def inputs(*additional):
    """Use canonical repository paths for the checkpoint and its downstream graders."""
    files = [HERE / "check.py", HERE / "traces.py", Path(contract.__file__),
             CASE / "lifecycle-sequences/grade.py", GRAPH, PACKING, *REFERENCES,
             CASE / "evolution/e2/cancellation_checks.py", CASE / "evolution/harness.py",
             REPO / "cohesive_evals/oracles/decisions.py", REPO / "cohesive_evals/oracles/queries.py",
             REPO / "cohesive_evals/oracles/protocol.py", *additional]
    return {str(path.resolve().relative_to(REPO)): sha(path) for path in files}


def packing_checks():
    """Keep the standalone packing oracle's harness import local to loading it."""
    search = sys.path.copy()
    try:
        sys.path.insert(0, str(PACKING.parent.parent))
        return runpy.run_path(str(PACKING))
    finally:
        sys.path[:] = search


def checkpoint(build, folder):
    """Check each offline command and the HTTP snapshot across abrupt process death."""
    if not __debug__:
        raise RuntimeError("Run without Python optimization")
    with verification_run(folder, "lean-shipping", contract.Mismatch) as db:
        manifest = prepare.verify(build, lifecycle)
        evidence = inputs()
        checks = []
        db.condition = "offline"
        # The legacy offline oracle loads the .NET fixture's own prepare and pilot
        # modules. Keep those imports separate from the standalone host adapter.
        run(sys.executable, "-B", HERE / "traces.py", build, folder)
        offline = read_json(folder / "comparisons.json")
        contract.expect("offline coverage", offline["paths"], 130, checks)
        contract.expect("offline equivalence", offline["differences"], [], checks)
        db.condition = "persisted shipping"
        packing = packing_checks()
        orders = packing["fixture"]()["orders"]
        orders.append(dict(id="legacy", status="Submitted", remaining=3))
        with qualify.Scenario(db, build, "shipping") as case:
            case.seed(dict(orders=orders, inventory=[], reservations=[]))
            api = case.launch()
            routes = contract.lifecycle_routes(api, packing)
            contract.before_restart(api, checks)
            contract.after_restart(case.restart(), checks)
        if manifest != prepare.verify(build, lifecycle) or evidence != inputs():
            raise ValueError("Checkpoint inputs changed during verification")
        db.report(dict(checks=checks, routes=routes, offline=offline,
                       traces=sha(folder / "traces.json"), verifier=evidence,
                       build=sha(build / "build.json")))


def baseline(build, output):
    """Require both live runs on the same deployment before publishing a baseline row."""
    manifest = prepare.verify(build, lifecycle)
    shipping, recovery = (read_json(output / phase / "report.json")
                          for phase in ("shipping", "recovery"))
    if not (shipping["passed"] and recovery["passed"] and
            shipping["conditions"]["build"] == sha(build / "build.json") and
            shipping["conditions"]["verifier"] == inputs() and
            recovery["conditions"]["build"] == manifest and
            recovery["conditions"]["verifier"] == qualify.verifier_inputs() and
            shipping["postgresImageId"] == recovery["postgresImageId"]):
        raise ValueError("Checkpoint and durability evidence do not match")
    facts = read_json(output / "recovery/regression/invariants.json")
    for reference in REFERENCES:
        contract.expect("matched settled inventory", facts, read_json(reference)["invariantSequences"], [])
    # This row is only emitted after the named, observed gates above. Never
    # automatically give credit to new obligations added to the graph.
    outcomes = {"inventory.identity": "pass", "inventory.conservation": "pass",
                "lifecycle.commands": "pass", "lifecycle.restart": "pass"}
    first = read_json(GRAPH)["tasks"][0]
    if first["id"] != "baseline" or set(first["checks"]) != outcomes.keys():
        raise ValueError("Reconcile the baseline with the current obligation graph")
    dump(output / "baseline.json", dict(
        version=1, graphSha256=sha(GRAPH), condition="lean-rust", run="development-checkpoint",
        steps=[dict(task="baseline", status="observed", outcomes=outcomes)]))


def check(build, output):
    """Run on fresh stores only. A failed phase leaves diagnostic evidence and no baseline."""
    output.mkdir(parents=True)
    checkpoint(build, output / "shipping")
    qualify.qualify(build, output / "recovery", lifecycle)
    baseline(build, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    check(args.build.resolve(), args.output.resolve())
