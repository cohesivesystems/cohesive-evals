"""Replay the public shipping and recovery suites on one freshly deployed Lean HTTP API."""
import argparse
from contextlib import contextmanager
from pathlib import Path
import runpy
import sys

from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import run

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lean-rust"))
import release as fixture
from release import lifecycle, prepare
import qualify
import check as checkpoint
import upgrade
from checkpoint.lifecycle_checks import Mismatch, expect, lifecycle_routes


def inputs():
    """Record independent graders and the adapter used to drive them."""
    paths = [Path(__file__).resolve(), lifecycle.HERE / "evidence/shipping.json", upgrade.HERE / "upgrade.py", upgrade.DRIVER / "grade_release.py",
             upgrade.DRIVER / "release_oracle.py"]
    return checkpoint.inputs() | {str(p.relative_to(lifecycle.CASE)): sha(p) for p in paths}


def restart(case):
    """Start from the driver's held order and restart without migrating the pinned database."""
    case.seed(dict(orders=[dict(id="legacy", status="Packed", remaining=3)],
                   inventory=[], reservations=[]))
    api = case.launch()
    checks = []
    expect("initial hold", upgrade.request(api, "hold")[0], 200, checks)
    # Rejected bindings must not dispatch or publish a receipt. A domain
    # rejection consumes an occurrence and returns its declared status and code.

    def count():
        """Count writes through a separate read-only connection."""
        return case.observe("SELECT count(*) FROM cohesive.receipts")

    before = count()
    expect("fixed override", api.request("POST", "/orders/legacy/release", {"held": False})[0],
           400, checks)
    expect("wrong method", api.request("GET", "/orders/legacy/ship")[0], 405, checks)
    status, issues = api.request("POST", "/orders/legacy/ship", {"quantity": "1"})
    expect("type mismatch", status, 422, checks)
    expect("field", [issue["path"] for issue in issues["errors"]], ["/quantity"], checks)
    expect("no invalid receipts", count(), before, checks)
    expect("guard", upgrade.request(api, "ship", 0),
           (400, dict(code="orders.ship.InvalidQuantity", status=400)), checks)
    expect("guard receipt", count(), before + 1, checks)
    case.kill()

    @contextmanager
    def open_host():
        """Give each phase a fresh process over the original store."""
        active = case.launch()
        yield lambda *args: upgrade.request(active, *args)
        case.kill()

    report = upgrade.grade_release.exercise_host(open_host)
    expect("release example", report["failures"], [], checks)
    return dict(bindings=checks, scenario=report["passed"])


def verify_http(build, folder):
    """Require the previous offline results and live HTTP behavior in separate fresh stores."""
    if not __debug__:
        raise RuntimeError("The reference assertions require an unoptimized Python interpreter")
    with verification_run(folder, "lean-http", Mismatch) as db:
        manifest = prepare.verify(build, fixture)
        sources = inputs()
        db.condition = "offline"
        run(sys.executable, "-B", lifecycle.HERE / "traces.py", build, folder)
        offline = read_json(folder / "comparisons.json")
        baseline = lifecycle.HERE / "evidence/shipping.json"
        expect("retained offline results", offline, read_json(baseline)["conditions"]["offline"], [])
        results = dict(offline=offline, baseline=sha(baseline))
        for name, test in (
            ("fresh", lambda case: upgrade.fresh(
                case, runpy.run_path(str(checkpoint.PACKING)), lifecycle_routes)),
            ("restart", restart),
            ("bounded", upgrade.explore),
        ):
            db.condition = name
            with qualify.Scenario(db, build, name) as case:
                results[name] = test(case)
        if prepare.verify(build, fixture) != manifest or sources != inputs():
            raise ValueError("Build or oracle changed during verification")
        db.report(dict(build=manifest, inputs=sources, **results))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build, output = args.build.resolve(), args.output.resolve()
    verify_http(build, output / "shipping")
    qualify.qualify(build, output / "recovery", fixture)
