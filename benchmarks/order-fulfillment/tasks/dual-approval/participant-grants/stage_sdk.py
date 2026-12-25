"""Rebuild the two #292 author inputs with pinned tooling and optional starter comments."""
import argparse
from pathlib import Path
import shutil

from author_session import tool_digest
from cohesive_evals.evidence import dump, read_json, sha
from mounts import configure, extract_tool
from participant import files
from sdk_release import checked, relock, upgrade
from warehouse_replay import apply

BASE = Path(__file__).resolve().parents[1]
ARMS = ("cohesive", "cohesive-mcp")


def change_sdk(work, feed, sdk):
    """Relock the application and tests offline and reject unrelated changes to either starter."""
    before = files(work)
    upgrade(work, feed, sdk["previous"], sdk["manifest"], sdk["tools"], include_tests=True)
    after = files(work)
    projects = ("src/Fulfillment.Application", "tests/Fulfillment.Tests")
    allowed = {f"{p}/{name}" for p in projects for name in (Path(p).name + ".csproj", "packages.lock.json")}
    for name in before.keys() | after.keys():
        if name.startswith("packages/Cohesive.") or name in allowed:
            continue
        if before.get(name) != after.get(name):
            raise ValueError(f"Unexpected starter edit to {name}")
    return after


def tools(previous, root, feed, sdk):
    """Use the same exporter source and launcher with CLI and MCP from the application release."""
    template = root / "template"
    shutil.copytree(previous / "template", template)
    old = read_json(BASE / "pins/cohesive-mcp.json")
    if tool_digest(template / "Development") != old["exporterSha256"]:
        raise ValueError("Wrong baseline exporter")
    change_sdk(template, feed, sdk)
    project = template / "Development/Fulfillment.Development.csproj"
    project.write_text(project.read_text().replace(sdk["previous"], sdk["revision"][:8]))
    relock(template, "Development")
    configure(root, feed)
    cli = root / "host-only/cli"
    extract_tool(feed, "Cohesive.Sdk.Cli", cli)
    old_cli = previous / "host-only/cli"
    if tool_digest(old_cli) != old["discoveryCliSha256"]:
        raise ValueError("Wrong baseline CLI")
    shutil.copy(old_cli / "cohesive", cli)
    for target in (template, cli):
        shutil.copy(feed / "dependency-manifest.json", target)


def prepare(previous, root, feed, *, sdk_path=BASE / "replay/sdk.json", restaged=False):
    """Check the original task, each author's parent and the provider archives before sealing."""
    sdk = read_json(sdk_path)
    baseline = read_json(BASE / "pins/sources.json")
    root.mkdir(parents=True)
    stage = root / "stage"
    stage.mkdir()
    task = previous / "stage/task.md"
    shutil.copy(task, stage)
    sources = {}
    for arm in ARMS:
        pin = baseline[arm].copy()
        source = previous / "inputs" / arm / "work"
        if tool_digest(source) != pin["tree"] or sha(task) != pin["task"]:
            raise ValueError(f"Wrong parent or task for {arm}")
        target = root / "inputs" / arm / "work"
        shutil.copytree(source, target)
        archive = stage / "evidence" / arm
        shutil.copytree(previous / "stage/evidence" / arm, archive)
        checkpoint = archive / "checkpoint.json"
        metadata = read_json(checkpoint)
        if metadata["authorImage"] != pin["image"] or metadata["source"] != files(source):
            raise ValueError(f"Wrong author checkpoint for {arm}")
        # A local pg_dump of the same fixture has different physical bytes. Only a
        # reconstruction can use it, and both arms must still receive the same dump.
        if restaged:
            pin["database"] = metadata["databaseSha256"]
        if metadata["databaseSha256"] != pin["database"]:
            raise ValueError(f"Database metadata mismatch for {arm}")
        for name, key in (("database.dump", "database"), ("provider-ledger.json", "provider"),
                          ("payment-ledger.json", "payment"), ("search.tar.gz", "search")):
            checked(archive / name, pin[key])
        metadata["source"] = change_sdk(target, feed, sdk)
        if "starterComments" in sdk:
            # Apply the same reviewed comment patch to both authors, never to the exporter.
            patch = checked(sdk_path.with_name("starter.patch"), sdk["starterComments"])
            apply(target, patch)
            metadata["source"] = files(target)
        dump(checkpoint, metadata)
        sources[arm] = dict(pin, tree=tool_digest(target))
    if len({row["database"] for row in sources.values()}) != 1:
        raise ValueError("Both authors must start with identical database bytes")
    tools(previous, root, feed, sdk)
    dump(root / "sources.json", sources)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("feed", type=Path)
    parser.add_argument("--sdk", type=Path, default=BASE / "replay/sdk.json",
                        help="Pinned SDK metadata for this trial")
    parser.add_argument("--restaged", action="store_true", help="Replay with a freshly dumped membership fixture")
    args = parser.parse_args()
    prepare(args.previous.resolve(), args.root.resolve(), args.feed.resolve(),
            sdk_path=args.sdk, restaged=args.restaged)
