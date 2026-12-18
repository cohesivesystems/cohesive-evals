"""Check published explanation pages against independently reviewed source, without opening IR."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from author_session import tool_digest
from cohesive_evals.evidence import dump, read_json, sha
from mounts import extract_tool
from refresh import refresh
from sdk_release import checked

HERE = Path(__file__).resolve().parent
LOAD = HERE.parents[5] / "relations/sequence/materialized-view/twelve"
TOOLS = "3a7e26c9fb8fa967686cb0500006e75876b129ccdeec6a9f56afffe3e432eb12"
MANIFEST = "60b6dbd2db539bba58a7534eb8a91dc545764c197b3f88687a7fe90d7633897d"
APPROVAL = {
    "partner": [
        "approve-recovery process partner/approve-recovery grants [fulfillment.approve]",
        "reviews query partner/collections/reviews grants [fulfillment.read]",
        "uses partner/collections/reviews (absent)",
    ],
    "partner/approve-recovery": [
        "consumer partner (exact)", "root transaction requires ReadCommitted",
        "transition partner-recovery/approve", "transition partner-reservation/recover",
    ],
    "partner-reservation/recover": [
        "consumer partner/approve-recovery (exact)", 'RecoveryState Eq "NeedsReview"',
        'RecoveryKey Eq ""', "set RecoveryKey = parameter Key",
    ],
    "partner-inventory/requests/recover": [
        "retry StableIdentity, ambiguous Reconcile, unresolved Escalate",
        "retention 1.00:00:00, duplicate ReusePriorDisposition", "terminal receipt",
        "Delivery worker bindings are outside the request contract.",
    ],
}


def inspect(tool, root, identity, expected, *, changed=None, pages=None):
    """Grade first-page facts and snapshot-pinned traversal. CLI failures remain setup errors."""
    snapshot = None
    sizes = []
    offset = 0
    while True:
        args = ["dotnet", tool, "explain", identity, "--root", root]
        if snapshot:
            args.extend(["--snapshot", snapshot, "--offset", str(offset)])
        raw = subprocess.run(args, check=True, capture_output=True, timeout=40).stdout
        page = json.loads(raw)
        sizes.append(len(raw))
        if len(raw) > 2048 or page["id"] != identity:
            raise AssertionError(f"{identity}: invalid page size or identity")
        freshness = "stale" if changed else "declared inputs match"
        if page["freshness"] != freshness or page["changedInputs"] != int(bool(changed)):
            raise AssertionError(f"{identity}: incorrect freshness")
        facts = page["facts"]
        if offset == 0:
            snapshot = page["snapshotId"]
            count = page["total"]
            first = facts
            for fragment in expected:
                if not any(fragment in fact for fact in facts):
                    raise AssertionError(f"{identity}: missing {fragment} on first page")
            if changed and f"changed input {changed}" not in facts:
                raise AssertionError(f"{identity}: missing changed path")
        if not facts or snapshot != page["snapshotId"] or count != page["total"]:
            raise AssertionError(f"{identity}: inconsistent continuation")
        if pages is not None:
            (pages / f"{offset}.json").write_bytes(raw)
        offset += len(facts)
        if offset == count and page["nextOffset"] is None:
            break
        if offset >= count or page["nextOffset"] != offset:
            raise AssertionError(f"{identity}: lost facts at {offset}")
    return {"id": identity, "snapshot": snapshot, "pageBytes": sizes, "freshness": freshness,
            "firstPage": first, "totalFacts": count}


def load_search(tool, template, scratch, trial, arm, pages=None):
    """Compile an archived relation copy and check the declared primary and tie-break order."""
    source = LOAD / "authors/blind/inputs" / str(trial) / f"{arm}.cs"
    root = scratch / f"{trial}-{arm}"
    shutil.copytree(HERE / "LoadSearch", root)
    shutil.copyfile(LOAD / "Contract.cs", root / "Contract.cs")
    # Only expose the existing private plan to the export entry point in the scratch assembly.
    text = source.read_text()
    anchor = "static readonly RootedRelation<Document> Plan = Build();"
    if text.count(anchor) != 1:
        raise ValueError(f"Unexpected plan declaration in {source}")
    text = text.replace("private " + anchor, anchor)
    (root / "Search.cs").write_text(text.replace(anchor, "internal " + anchor))
    subprocess.run(["dotnet", "restore", "--source", template / "packages", "--source",
                    Path.home() / ".nuget/packages", "-v:q"], cwd=root, check=True, timeout=90)
    subprocess.run(["dotnet", "run", "--no-restore", "-v:q"], cwd=root, check=True, timeout=90)
    order = "Id ordinal" if trial == 3 else "Sequence ascending then Id ordinal"
    fact = f"collection Stops order {order}"
    if pages is not None:
        pages = pages / f"{trial}-{arm}"
        pages.mkdir(parents=True)
    result = inspect(tool, root, "LoadSearch", [fact], pages=pages)
    orders = [line for line in result.pop("firstPage") if line.startswith("collection Stops order ")]
    if orders != [fact]:
        raise AssertionError(f"{trial}-{arm}: conflicting stop order")
    return dict(result, trial=trial, arm=arm, source=sha(source), order=orders[0])


def require_refusal(facts):
    """Require the self-approval branch itself to return Forbidden, even if other branches do too."""
    targets = [line.rsplit(" to ", 1)[-1] for line in facts
               if " if (" in line and ".Entity.ProposedBy Eq process.input.Actor)" in line]
    if len(targets) != 1 or f'{targets[0]} return "Forbidden"' not in facts:
        raise AssertionError("Self-approval refusal not demonstrated")


def approval(tool, template, source, root):
    """Export the frozen submission offline and check approval, retry and stale-input evidence."""
    digest = tool_digest(source)
    if digest != read_json(HERE.parent / "gpt/public.json")["submittedTree"]:
        raise ValueError("Unverified submission")
    shutil.copytree(source, root)
    shutil.copytree(template / "Development", root / "Development")
    for name in ("DEVELOPMENT.md", "dependency-manifest.json"):
        shutil.copyfile(template / name, root / name)
    refresh(source, template, root / "artifacts")
    reports = [inspect(tool, root, key, facts) for key, facts in APPROVAL.items()]
    process = next(item for item in reports if item["id"] == "partner/approve-recovery")
    require_refusal(process["firstPage"])
    path = "src/Fulfillment.Application/PartnerReservationEndpoints.cs"
    with (root / path).open("a") as stream:
        stream.write("\n// Local edit after export.\n")
    stale = inspect(tool, root, "partner", [], changed=path)
    return {"submittedTree": digest, "answers": reports, "stale": stale["freshness"],
            "changed": path, "stalePageBytes": stale["pageBytes"]}


def main():
    """Verify the release pins and write evidence only after every source check passes."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("feed", "template", "source", "report"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--pages", type=Path, help="Save original Load Search CLI pages by offset")
    args = parser.parse_args()
    checked(args.feed / "dependency-manifest.json", MANIFEST)
    checked(args.feed / "development-tools.sha256", TOOLS)
    with tempfile.TemporaryDirectory() as directory:
        scratch = Path(directory).resolve()
        extract_tool(args.feed, "Cohesive.Sdk.Cli", scratch / "tool")
        tool = scratch / "tool/Cohesive.Sdk.Cli.dll"
        template = args.template.resolve()
        pins = HERE.parents[1] / "participant-grants/compact/timing-trial/pins/cohesive-mcp.json"
        if tool_digest(template / "Development") != read_json(pins)["exporterSha256"]:
            raise ValueError("Unexpected workspace exporter")
        loads = [load_search(tool, template, scratch, trial, arm, args.pages)
                 for trial in (1, 2, 3) for arm in ("parent", "candidate")]
        later = approval(tool, template, args.source.resolve(), scratch / "approval")
        dump(args.report, {"manifest": MANIFEST, "tools": TOOLS, "exporter": tool_digest(template / "Development"),
                           "loadSearch": loads, "approval": later})


if __name__ == "__main__":
    main()
