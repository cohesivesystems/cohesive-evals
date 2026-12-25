"""Inspect the partner contract over real MCP and check offline refresh failures on scratch copies."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

from author_session import tool_digest
from cohesive_evals.evidence import dump, read_json, sha
from refresh import refresh, server_manifest
from warehouse_replay import apply

HERE = Path(__file__).resolve().parent
CLIENT = HERE.parent / "mcp/Admission/bin/Debug/net10.0/Admission.dll"
CONTROLS = HERE / "results/exporter"
EXPECTED = {"reserve": ["fulfillment.write"], "expire": ["fulfillment.write"],
            "status": ["fulfillment.read"], "reviews": ["fulfillment.read"]}


def inspect(work, template, output, base):
    """Require a fresh service, its exact four grants and a passing SDK validation."""
    refresh(work, template, output)
    launch = output / "launch.json"
    dump(launch, server_manifest(work, template, output, base))
    raw = subprocess.check_output(["dotnet", CLIENT, work, launch, "--service", "partner"],
                                  text=True, timeout=200)
    report = json.loads(raw)
    if report["operations"] != EXPECTED:
        raise AssertionError(f"Unexpected partner authorization contract: {report['operations']}")
    return report


def reject(work, template, output, base, diagnostic):
    """Demand the intended export failure and preserve the last complete snapshot."""
    previous = sha(output / "development.json")
    # Capture the child exporter's diagnostic without storing a transcript or
    # treating unrelated build, container or setup errors as a passing control.
    result = subprocess.run([sys.executable, HERE.parent / "driver/refresh.py", work, template,
                             output, base, output / "unexpected.json"], capture_output=True, text=True, timeout=200)
    if result.returncode == 0 or diagnostic not in result.stderr:
        raise AssertionError(f"Expected {diagnostic}, got {result.stderr[-1800:]}")
    if sha(output / "development.json") != previous:
        raise AssertionError("Failed export replaced the published snapshot")


def verify(root, output):
    """Compare untouched submissions with a separate MCP copy that drops its offline-only code."""
    base = root / "host-only/cohesive-mcp.json"
    template = root / "template"
    clean = output / "without-fallback"
    output.mkdir(parents=True, exist_ok=False)
    cases = {"starter": root / "inputs/cohesive/work"}
    for arm in ("cohesive", "cohesive-mcp"):
        work = root / "submitted" / arm
        if tool_digest(work) != read_json(HERE / "results" / arm / "public.json")["submittedTree"]:
            raise ValueError(f"Changed frozen {arm} submission")
        cases[arm] = work
    shutil.copytree(cases["cohesive-mcp"], clean)
    apply(clean, CONTROLS / "remove-fallback.patch")
    cases["simplified"] = clean
    reports = {name: inspect(work, template, output / name, base) for name, work in cases.items()}
    if len({report["subject"]["fingerprint"] for report in reports.values()}) != 1:
        raise AssertionError("Changing the directory wiring changed the service contract")

    recorded = output / "recorded"
    shutil.copytree(template, recorded)
    apply(recorded, CONTROLS / "recorded.patch")
    reject(cases["cohesive"], recorded, output / "cohesive", base,
           "Unable to resolve service for type 'Cohesive.Identity.ICurrentMembershipDirectory'")
    unsafe = output / "lookup"
    shutil.copytree(clean, unsafe)
    shutil.copy(HERE / "LookupDuringExport.cs", unsafe / "src/Fulfillment.Application")
    reject(unsafe, template, output / "simplified", base, "Offline service export cannot resolve a live membership.")
    dump(output / "report.json", dict(exporter=tool_digest(template / "Development"),
                                     recordedExporter=tool_digest(recorded / "Development"),
                                     simplifiedSource=tool_digest(clean), services=reports,
                                     rejected=["missing directory", "live lookup"], retainedSnapshots=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    verify(args.root.resolve(), args.output.resolve())
