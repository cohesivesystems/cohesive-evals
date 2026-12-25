"""Compare two I7 histories on disposable restores. This does not grade an I7.1 implementation."""

import argparse
import json
from pathlib import Path
import secrets
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "partner-overrides"))
import qualify_overrides as i7
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness.sandbox import files
from grade_release import serve
from intake_checks import request, require


def observe(host, db, provider, layout, tokens, match):
    """Drive the authenticated edit and four pages, then check the public evidence for this order."""
    if match:
        i7.checks.formats.checks.fixture(provider, "touch", "/tmp/match")
    i7.checks.await_idle(host, provider, "opening", 0)
    i7.checks.await_idle(host, provider, "four", 1, gate=0)
    before = i7.oracle.capture(host, db, layout, tokens)
    key = before["actors"]["partner-b"]
    route = i7.oracle.path(key)
    operator = tokens["ACTIVITY_A"]
    require("protect", i7.oracle.reschedule(host, operator, route, "2027-02-02"), 204)
    for gate in (1, 2, 3):
        i7.checks.await_idle(host, provider, f"page-{gate}", gate + 1, gate=gate)
    require("source/pages", [row[1] for row in i7.checks.trace(provider) if row[2] == "page"], [0, 1, 2, 3])
    # A broken switch could make both histories identical and give a false positive.
    sent = json.loads(i7.checks.formats.checks.fixture(provider, "cat", "/tmp/last.json"))
    if len(sent) != 1 or sent[0]["version"] != 6 or sent[0]["number"] != "ext-17":
        raise ValueError("Expected the final amendment to ext-17")
    if ("requestedShipDate" in sent[0]) != match or (match and sent[0]["requestedShipDate"] != "2027-02-02"):
        raise ValueError("Fixture did not vary the requested date as specified")
    expected = {
        "origin": (200, dict(orderId=key, partner="partner-b", externalId="ext-17", revision=6)),
        "delivery": (200, dict(requestedShipDate="2027-02-02", deliveryNote="Side entrance", protectedBy="operator-a")),
        "decisions/4": (404, None),
        "decisions/5": (200, i7.oracle.decision("2027-02-03", "2027-02-02", "operator-a")),
        "decisions/6": (404, None),
    }
    observed = {}
    for name, answer in expected.items():
        observed[name] = request(host, operator, f"{route}/{name}")
        require(name, observed[name], answer)
    orders, reservations, _ = before["counts"]
    require("balance", i7.intake.counts(db, layout), (orders, reservations, 1))
    return observed, sent[0]


def compare(root, arm):
    """Build one qualified I7 tree and restore its own opening twice. Reject mismatched inputs."""
    pin = read_json(i7.HERE / f"{arm}-results.json")
    work = root / "reference"
    if pin["kind"] != "passed" or files(work / i7.updates.PROJECT) != pin["application"]:
        raise ValueError(f"Expected the qualified {arm} application")
    report = read_json(root / "results.json")
    if report["kind"] != "passed" or report["application"] != pin["application"] or report["sdk"] != pin["sdk"]:
        raise ValueError(f"Expected a passing I7 report for {arm}")
    tokens = {name: secrets.token_hex(20) for name in ("ACTIVITY_A", "ACTIVITY_B", "ACTIVITY_Bot", "partner_a", "partner_b")}
    modules = (i7.formats.HERE / "cartons.py", i7.HERE / "amendments.py")
    histories = {}
    source = {}
    persisted = {}
    tables = (i7.oracle.INTAKE[pin["store"]], "skipped_dates")
    with i7.intake.compiled_host(work, environment=tokens | i7.formats.SECOND) as (host, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-1200:])
        for case in ("omitted", "matching"):
            with i7.intake.carried_database(host, root / "i6.dump", report["opening"]) as db, \
                    i7.external_service(host, HERE / "contrast.py", 8586, modules=modules) as provider, serve(host):
                histories[case], source[case] = observe(
                    host, db, provider, i7.intake.LAYOUTS[pin["store"]], tokens, case == "matching")
                # Compare the complete business rows in this small fixture, excluding transport ledgers.
                persisted[case] = [i7.intake.scalar(db, f"SELECT jsonb_agg(t ORDER BY to_jsonb(t)) FROM {table} t")
                                   for table in tables]
    if source["matching"] != source["omitted"] | {"requestedShipDate": "2027-02-02"}:
        raise ValueError("Another input changed between histories")
    require("same-intake-and-decisions", persisted["matching"] == persisted["omitted"], True)
    require("same-public-evidence", histories["matching"], histories["omitted"])
    return dict(kind="passed", opening=report["opening"], revisionSix=source,
                identicalTables=list(tables), publicEvidence=histories["matching"])


def main():
    """Record named I7 assertion failures separately from build failures and fixture exceptions."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("conventional", type=Path)
    parser.add_argument("cohesive", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    results = {"fixture": sha(HERE / "contrast.py"), "probe": sha(Path(__file__))}
    for arm in ("conventional", "cohesive"):
        try:
            result = compare(getattr(args, arm).resolve(), arm)
        except i7.prior.WrongObservation as error:
            result = error.result
        except Exception as error:
            results[arm] = dict(kind="setup", error=type(error).__name__)
            dump(args.output, results)
            raise
        results[arm] = result
        dump(args.output, results)
        print(arm, result["kind"], flush=True)
        if result["kind"] != "passed":
            raise SystemExit(result)


if __name__ == "__main__":
    main()
