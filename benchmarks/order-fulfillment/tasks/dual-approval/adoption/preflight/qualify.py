"""Run preflight against verified #326 copies in disconnected SDK and PostgreSQL containers."""
import argparse
import json
from pathlib import Path
import shutil
import tempfile

from author_database import CONNECTION, POSTGRES_ENV, carried_database
from author_session import tool_digest
from cohesive_evals.evidence import dump, read_json, sha
from grade_release import DLL, PROJECT, command, compiled_host
from mounts import extract_tool
from sdk_release import checked, upgrade
from warehouse_replay import apply

HERE = Path(__file__).resolve().parent
PANEL = HERE.parent
PINS = read_json(PANEL / "pins/common.json")
MANIFEST = "e3d44c4129e021f9c76699a76ea060f2c5c30c19e3146e25472dd4dbfc8c8648"
TOOLS = "71b6aa194802f71dc847f21f31d1feab7056ed59bd5a52cd71353239c63b6705"


BASE = ("claude", "key-only", "mapped", "gpt")
HOLDOUTS = read_json(HERE / "holdouts.json")


def stage(root, feed, case, work, private):
    """Verify the submitted tree, apply optional diagnostic patches, then relock only the scratch app."""
    author = "gpt" if case == "gpt" else "claude"
    source = root / author / "submitted/cohesive"
    if tool_digest(source) != read_json(PANEL / author / "public.json")["submittedTree"]:
        raise ValueError(f"Unverified {author} submission")
    shutil.copytree(source, work)
    if case not in ("claude", "gpt"):
        apply(work, PANEL / "claude/separate-key.patch")
    if case == "mapped" or case in HOLDOUTS:
        apply(work, PANEL / "claude/mapped.patch")
    if case in HOLDOUTS:
        apply(work, checked(private / f"{case}.patch", HOLDOUTS[case]))
    apply(work, HERE / "host.patch")
    upgrade(work, feed, PINS["sdk"][:8], MANIFEST, TOOLS)
    extract_tool(feed, "Cohesive.Sdk.Cli", work / "tool")


def check(host):
    """Run the installed tool. A failed invocation or build cannot count as a diagnostic hit."""
    result = command(host, "env", f"ConnectionStrings__Orders={CONNECTION};Options=-c default_transaction_read_only=on",
                     "dotnet", "tool/Cohesive.Sdk.Cli.dll", "check", "--project",
                     f"{PROJECT}/Fulfillment.Application.csproj", check=False)
    if result.returncode not in (0, 1):
        raise RuntimeError(f"Preflight invocation failed: {result.stdout} {result.stderr}")
    report = json.loads(result.stdout)
    if report.get("build") != "passed" and report.get("code") != "check.build":
        raise RuntimeError(f"Build failed: {report}")
    if report.get("code") == "check.build":
        return {"exit": result.returncode, **report}
    # Retain all step names and every failure or skip without duplicating null fields.
    passed = [row["name"] for row in report["checks"] if row["status"] == "passed"]
    issues = [row for row in report["checks"] if row["status"] != "passed"]
    return {"exit": result.returncode, "build": report["build"], "passed": passed, "issues": issues}


def evaluate(args, case):
    """Install the submitted schema before checking. No partner, queue or HTTP host runs."""
    with tempfile.TemporaryDirectory() as temporary:
        work = Path(temporary) / "app"
        stage(args.root, args.feed, case, work, args.private)
        with compiled_host(work, environment=POSTGRES_ENV, image=PINS["sources"]["image"]) as (host, build):
            if case == "build":
                # This type mismatch has no executable. Only the CLI build diagnostic can qualify it.
                return check(host)
            if build.returncode:
                raise RuntimeError((build.stdout + build.stderr)[-2300:])
            with carried_database(host, args.dump, PINS["sources"]["database"]):
                setup = command(host, "dotnet", DLL, "--install-check-fixture", check=False)
                if setup.returncode:
                    raise RuntimeError((setup.stdout + setup.stderr)[-2300:])
                return check(host)


STEPS = {"persistence", "partner-api", "payment-api", "partner-inventory", "partner-inventory.schema",
         "payment-processor", "payment-processor.schema"}
COLUMN = "postgres.schema.columnMismatch"
VERSION = ("persistence", COLUMN, "cohesive_partner_recoveries", "observation_version", "bigint NOT NULL")
CONFLICT = ("partner-inventory", "DuplicateDeliveryTargetException",
            "partner-inventory/requests/replace", "partner-inventory/requests/recover", "replacement_key")
# Expected locations come from the planted changes and #326, independently of the SDK report.
TARGETS = {
    "claude": [VERSION, CONFLICT],
    "key-only": [VERSION],
    "mapped": [],
    "gpt": [],
    "service": [("partner-api", "services.missingRegistration", "PartnerApi")],
    "type": [("persistence", COLUMN, "cohesive_partner_recoveries", "proposed_by", "text", "character varying(64)")],
    "schedule": [("payment-processor.schema", COLUMN, "cohesive_payment_authorizations", "next_attempt")],
    "lease": [("partner-inventory", "ArgumentOutOfRangeException", "RequestTimeout", "RetryAfter")],
    "omission": [("partner-inventory", "delivery.missingHandler", "partner-inventory/requests/recover@1")],
}


def assess(rows):
    """Classify misses separately. Reject missing steps, wrong locations, false alarms and unrelated errors."""
    if set(rows) not in (set(BASE), set(BASE) | set(HOLDOUTS)):
        raise ValueError("Incomplete preflight panel")
    verdicts = {}
    for case, row in rows.items():
        if case == "build":
            if (row["exit"] != 1 or row.get("code") != "check.build" or row.get("checks") != "skipped"
                    or not all(text in row["message"] for text in ("PartnerDelivery.cs", "CS0411"))):
                raise ValueError("Expected a compiler diagnostic with the application checks skipped")
            verdicts[case] = "build"
            continue
        if row.get("build") != "passed":
            raise ValueError(f"{case}: build errors cannot count as registration or schema diagnostics")
        issues = {item["name"]: item for item in row["issues"]}
        names = row["passed"] + [item["name"] for item in row["issues"]]
        if set(names) != STEPS or len(names) != len(STEPS):
            raise ValueError(f"{case}: incomplete or repeated checks")
        if row["exit"] != int(bool(issues)):
            raise ValueError(f"{case}: inconsistent exit")
        if not issues and TARGETS[case]:
            verdicts[case] = "missed"
            continue
        for name, code, *parts in TARGETS[case]:
            failure = issues.pop(name, {})
            if (failure.get("status") != "failed" or failure["code"] != code
                    or not all(part in failure["message"] for part in parts)):
                raise ValueError(f"{case}: wrong diagnostic for {name}")
            if name == "partner-inventory":
                skipped = issues.pop(name + ".schema", {})
                if skipped.get("status") != "skipped" or skipped.get("code") != "check.prerequisite":
                    raise ValueError(f"{case}: dependency was not skipped")
        if issues:
            raise ValueError(f"{case}: unexpected failures or skips {issues}")
        verdicts[case] = "detected" if TARGETS[case] else "clean"
    return verdicts


def main():
    """Write a compact report only when all cases complete."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("feed", type=Path)
    parser.add_argument("dump", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--private", type=Path)
    args = parser.parse_args()
    cases = (*BASE, *HOLDOUTS) if args.private else BASE
    rows = {}
    for case in cases:
        rows[case] = evaluate(args, case)
        print(case, rows[case]["exit"], flush=True)
    report = {
        "sdk": read_json(args.feed / "dependency-manifest.json")["sourceRevision"],
        "manifest": MANIFEST,
        "host": sha(HERE / "host.patch"),
        "database": PINS["sources"]["database"],
        "holdouts": HOLDOUTS if args.private else {},
        "cases": rows,
    }
    report["assessment"] = assess(rows)
    dump(args.output, report)
    print(report["assessment"])
    if "missed" in report["assessment"].values():
        raise SystemExit("Preflight missed a required regression. See the saved assessment.")


if __name__ == "__main__":
    main()
