"""Grade the maintainer-built partial release and retain a two-step development trajectory."""
import argparse
from importlib import import_module
from pathlib import Path
import sys

from cohesive_evals import evolution
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import run

release = import_module("benchmarks.order-fulfillment.tasks.partial-release.lean-rust.release")
upgrade = import_module("benchmarks.order-fulfillment.tasks.partial-release.lean-rust.upgrade")
checkpoint = import_module("benchmarks.order-fulfillment.tasks.checkpoint.lean-rust.check")
lifecycle = import_module("benchmarks.order-fulfillment.tasks.checkpoint.lean-rust.lifecycle")
prepare = import_module("benchmarks.order-fulfillment.durability.lean-rust.prepare")
qualify = import_module("benchmarks.order-fulfillment.durability.lean-rust.qualify")
contract = import_module("benchmarks.order-fulfillment.tasks.checkpoint.lifecycle_checks")
BASE = lifecycle.HERE / "evidence"


def inputs():
    """Bind migration inputs and actual release oracles to the carried checkpoint."""
    return upgrade.inputs(
        Path(__file__), upgrade.MIGRATION, upgrade.DRIVER / "partial-release.md",
        BASE / "baseline.json", BASE / "build.json")


def builds(old, new):
    """Permit rebuilt platform binaries while requiring the exact inherited application."""
    prior = prepare.verify(old, lifecycle)
    expected = read_json(BASE / "build.json")
    for name in (prepare.MODEL, "offline.cohesive", *lifecycle.SOURCES, "baseline.patch"):
        if prior["hashes"][name] != expected["hashes"][name]:
            raise ValueError(f"Checkpoint changed: {name}")
    return dict(old=sha(old / "build.json"), new=prepare.verify(new, release))


def verify_upgrade(old, new, folder):
    """Use independent stores for the real upgrade, two failure controls and new deployments."""
    if not __debug__:
        raise RuntimeError("Run without Python optimization")
    with verification_run(folder, "lean-release", contract.Mismatch) as db:
        pins = builds(old, new)
        sources = inputs()
        db.condition = "inherited offline lifecycle"
        run(sys.executable, "-B", lifecycle.HERE / "traces.py", new, folder)
        offline = read_json(folder / "comparisons.json")
        contract.expect("inherited sequences", offline,
                        read_json(BASE / "shipping.json")["conditions"]["offline"], [])
        results = dict(offline=offline, traces=sha(folder / "traces.json"))
        for name, build, test in (
            ("carried", old, lambda case: upgrade.carried(case, new)),
            ("pending", old, upgrade.refuse_pending),
            ("drift", old, upgrade.refuse_drift),
            ("fresh", new, lambda case: upgrade.fresh(
                case, checkpoint.packing_checks(), contract.lifecycle_routes)),
            ("bounded", new, upgrade.explore),
        ):
            db.condition = name
            with qualify.Scenario(db, build, name) as case:
                results[name] = test(case)
        if pins != builds(old, new) or sources != inputs():
            raise ValueError("Application or oracle changed during upgrade")
        db.report(dict(build=pins, inputs=sources, **results))


def record(old, new, output):
    """Publish a passing reference only after both interpreters and the durable host pass."""
    upgrade_report = read_json(output / "upgrade/report.json")
    recovery = read_json(output / "recovery/report.json")
    pins = builds(old, new)
    if not (upgrade_report["passed"] and recovery["passed"] and
            upgrade_report["conditions"]["inputs"] == inputs() and
            upgrade_report["conditions"]["build"] == pins and
            recovery["conditions"]["build"] == pins["new"] and
            recovery["conditions"]["verifier"] == qualify.verifier_inputs() and
            recovery["postgresImageId"] == upgrade_report["postgresImageId"]):
        raise ValueError("Mismatched upgrade and regression evidence")
    facts = read_json(output / "recovery/regression/invariants.json")
    for reference in checkpoint.REFERENCES:
        contract.expect("retained inventory", facts, read_json(reference)["invariantSequences"], [])
    trajectory = read_json(BASE / "baseline.json")
    trajectory["run"] = "lean-rust-development-partial-release"
    # Each row is a positive control, not a partial score for a failed run.
    # Fixed names make the scorer reject an unreviewed change to the graph.
    outcomes = {key: "pass" for key in (
        "inventory.identity", "inventory.conservation", "lifecycle.commands", "lifecycle.restart",
        "release.upgrade", "release.grant", "release.consume", "release.revocation")}
    trajectory["steps"].append(dict(task="partial-release", status="observed", outcomes=outcomes))
    path = output / "trajectory.json"
    dump(path, trajectory)
    dump(output / "score.json", evolution.report(checkpoint.GRAPH, path))


def evaluate(old, new, output):
    """Run the private checks with fresh output and a full recovery regression."""
    output.mkdir(parents=True)
    verify_upgrade(old, new, output / "upgrade")
    qualify.qualify(new, output / "recovery", release)
    record(old, new, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    evaluate(args.old.resolve(), args.new.resolve(), args.output.resolve())
