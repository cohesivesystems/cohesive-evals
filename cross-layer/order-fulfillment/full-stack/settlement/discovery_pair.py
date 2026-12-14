"""Prepare matched CLI-only and CLI plus MCP arms from one verified settlement application."""
import argparse
from collections import Counter
from pathlib import Path
import shutil
import subprocess
import sys

from audit import DELIVERY, REPEAT, ROOT, RUN, checkpoint, grades, rebuild, validate_dispatch
from author_session import record, tool_digest
from cohesive_evals.evidence import dump, read_json, sha, trace_events
from discovery import GUIDE, check, render_guide, with_capabilities
from discovery_report import guide_reads
from grade_release import command, compiled_host
from participant import files
from transcripts import intervals
from warehouse_replay import apply
from sdk_release import checked

sys.path.insert(0, str(ROOT / "mcp"))
from mounts import configure, extract_tool

PARENT = "cohesive-mcp"
ARMS = ("cohesive", PARENT)
PAIR = REPEAT.parent / "settlement-03"
INDEXED = PAIR.parent / "settlement-04"
RELEASE = PAIR / "tools.json"


def prepare_tools(destination, feed):
    """Check both published tool packages and expose only the CLI to participant shells."""
    release = read_json(RELEASE)
    checked(feed / "dependency-manifest.json", release["manifest"])
    checked(feed / "development-tools.sha256", release["checksums"])
    configure(destination, feed)
    cli = destination / "host-only/cli"
    extract_tool(feed, "Cohesive.Sdk.Cli", cli)
    shutil.copyfile(checked(REPEAT / "sdk.json", read_json(DELIVERY)["manifestSha256"]),
                    cli / "dependency-manifest.json")
    launcher = cli / "cohesive"
    launcher.write_text('#!/bin/sh\nexec dotnet /opt/cohesive/Cohesive.Sdk.Cli.dll "$@"\n')
    launcher.chmod(0o755)
    server = cli.parent / "server"
    if (tool_digest(cli) != release["cliTree"] or tool_digest(server) != release["serverTree"]
            or sha(server / "Cohesive.Adapters.Mcp.Development.dll") != release["serverDll"]):
        raise ValueError("Published tool files differ from the paired trial")
    return cli


def dispatch_for(arm, source, digest):
    """Hold the application and task fixed. Only the MCP author gets snapshot refresh instructions."""
    parent = read_json(REPEAT / PARENT / "dispatch.json")
    packet, marker, _ = parent["packet"].partition("\nSemantic MCP tools inspect")
    if not marker or arm not in ARMS:
        raise ValueError("Unknown dispatch or missing MCP instructions")
    parent["arm"] = arm
    parent["source"] = source
    if arm != PARENT:
        parent["packet"] = packet
    # Preserve the driver's field order for the pre-inference dispatch digest.
    result = {}
    for key, value in parent.items():
        result[key] = value
        if key == "authorImage":
            result["discoveryCliSha256"] = digest
    return result


def prepare(source, destination, feed, *, pair=PAIR):
    """Fork the reconstructed starter, cold-test its guide and pin the dispatch before inference."""
    previous = read_json(REPEAT / PARENT / "dispatch.json")
    if files(source) != previous["source"]:
        raise ValueError("Use the unmodified delivery starter before the author patch")
    seed = checkpoint(PARENT)
    cli = prepare_tools(destination, feed)
    server = cli.parent / "server"
    digest = tool_digest(cli)
    guide = render_guide(source, read_json(REPEAT / "sdk.json"))
    if guide != (PAIR / GUIDE.name).read_text():
        raise ValueError("Generated guide no longer matches the paired trial")
    if pair == INDEXED:
        # Use the verified tool's complete output. Never select topics using participant requirements.
        catalog = subprocess.run(["dotnet", cli / "Cohesive.Sdk.Cli.dll", "capabilities"],
                                 text=True, stdout=subprocess.PIPE, check=True).stdout
        guide = with_capabilities(guide, catalog)
        if guide != (pair / GUIDE.name).read_text():
            raise ValueError("The published index differs from the archived starter")
    stage = destination / "stage"
    stage.mkdir()
    shutil.copyfile(ROOT / "settlement/task.md", stage / "task.md")
    for arm in ARMS:
        work = destination / "inputs" / arm / "work"
        shutil.copytree(source, work)
        (work / GUIDE.name).write_text(guide)
        archive = stage / "evidence" / arm
        shutil.copytree(RUN / PARENT / "input", archive)
        record(archive / "checkpoint.json", dict(seed, arm=arm, source=files(work)))
        packet = destination / f"{arm}-dispatch.json"
        record(packet, dispatch_for(arm, files(work), digest))
        pins = read_json(REPEAT / arm / "pins.json")
        pins["discoveryCliSha256"] = digest
        pins["dispatchSha256"] = {arm: sha(packet)}
        if arm == PARENT:
            pins["serverDll"] = sha(server / "Cohesive.Adapters.Mcp.Development.dll")
            pins["serverTreeSha256"] = tool_digest(server)
        record(archive / "pins.json", pins)
        # After the author sessions are frozen, reconstruction must reproduce
        # every pin, including the complete pre-inference dispatch digest.
        frozen = pair / arm / "pins.json"
        if frozen.exists() and read_json(frozen) != pins:
            raise ValueError(f"Cannot reproduce original pins for {arm}")
    if files(destination / "inputs/cohesive/work") != files(work):
        raise ValueError("CLI and MCP participant trees differ")
    print(check(work, previous["authorImage"], work / GUIDE.name))


def reconstruct(parents, packages, delivery, tools, destination, *, pair=PAIR):
    """Rebuild both submissions from their common payment parent without starting a new author."""
    starter = destination / "starter"
    rebuild(PARENT, parents, packages, starter, submitted=False, delivery_feed=delivery)
    prepare(starter / PARENT, destination, tools, pair=pair)
    for arm in ARMS:
        work = destination / "inputs" / arm / "work"
        frozen = pair / arm
        if files(work) != read_json(frozen / "dispatch.json")["source"]:
            raise ValueError(f"Starter does not match dispatch for {arm}")
        application = destination / "submitted" / arm
        shutil.copytree(work, application)
        apply(application, frozen / "submission.patch")
        control = destination / "without-refund" / arm
        shutil.copytree(application, control)
        apply(control, frozen / "control/without-refund-delivery.patch")
    if pair == INDEXED:
        check_registration(destination / "submitted" / PARENT)


def check_registration(work):
    """Check the frozen receipt transitions in a disposable container without changing the submission."""
    probe = INDEXED / "compatibility"
    image = read_json(INDEXED / PARENT / "dispatch.json")["authorImage"]
    project = "tests/Fulfillment.Tests"
    with compiled_host(work, image=image) as (host, build):
        build.check_returncode()
        # The application stays unchanged. Only the isolated test entry point is replaced.
        command(host, "sh", "-ec", 'printf "%s" "$1" > tests/Fulfillment.Tests/Program.cs',
                "sh", (probe / "Program.cs").read_text())
        command(host, "dotnet", "restore", project, "--locked-mode")
        result = command(host, "dotnet", "run", "--project", project, "--no-restore")
        if result.stdout != (probe / "output.txt").read_text():
            raise ValueError(f"Receipt registration evidence changed: {result.stdout}")


def input_growth(rows):
    """Group positive input growth by preceding actions. Mixed intervals cannot isolate a tool."""
    growth = Counter()
    for row in rows:
        actions = {action.get("tool", action["type"]) for action in row["actions"]}
        label = "noAction"
        if actions:
            label = next(iter(actions)) if len(actions) == 1 else "mixed"
        growth[label] += max(0, row["inputGrowth"])
    return dict(growth)


def check_control(result, attempts):
    """Require capture to have worked before crediting a missing refund to the disabled route."""
    counts = attempts["total"]
    if (result["kind"] != "behavioral" or result.get("assertion") != "commit-refunds"
            or attempts["committed"] != 1 or counts["POST captures"] != 1
            or counts["GET refunds"] != 0 or counts["POST refunds"] != 0):
        raise ValueError("Expected one capture and a missing refund with delivery disabled")
    return result["assertion"]


def index_excerpt(guide, original):
    """Reject additional edits and require the full published list in one completed read."""
    heading = "## SDK capabilities"
    _, marker, after = guide.partition(heading + "\n\n")
    if not marker:
        raise ValueError("Missing SDK index")
    block = after.partition("\n\n")[0]
    cards = "\n".join(line.removeprefix("- ") for line in block.splitlines())
    if with_capabilities(original, cards) != guide:
        raise ValueError("Only the alphabetized capability list may change")
    return block


def audit_pair(*, pair=PAIR):
    """Validate both arms against a single parent before replaying transcripts and checking grades."""
    parent = read_json(REPEAT / PARENT / "dispatch.json")
    seed = checkpoint(PARENT)
    validate_dispatch(PARENT, seed, read_json(REPEAT / PARENT / "session.json"), REPEAT / PARENT)
    hashes = read_json(RELEASE)
    source = dict(parent["source"])
    source[GUIDE.name] = sha(pair / GUIDE.name)
    excerpt = None
    if pair == INDEXED:
        excerpt = index_excerpt((pair / GUIDE.name).read_text(), (PAIR / GUIDE.name).read_text())
    results = []
    for arm in ARMS:
        run = pair / arm
        pins = read_json(run / "pins.json")
        actual = read_json(checked(run / "dispatch.json", pins["dispatchSha256"][arm]))
        if actual != dispatch_for(arm, source, hashes["cliTree"]):
            raise ValueError(f"Different task, SDK or author environment for {arm}")
        expected = read_json(REPEAT / arm / "pins.json")
        expected.update(discoveryCliSha256=hashes["cliTree"], dispatchSha256={arm: sha(run / "dispatch.json")})
        if arm == PARENT:
            expected.update(serverTreeSha256=hashes["serverTree"], serverDll=hashes["serverDll"])
        tools = {"cohesive": expected["tools"]} if arm == PARENT else {}
        if pins != expected or read_json(run / "session.json")["tools"] != tools:
            raise ValueError(f"Wrong tool exposure for {arm}")
        result = grades(arm, run, PARENT, pending_required=True)
        trace = run / "events.jsonl.gz"
        result["guideReadLines"] = list(guide_reads(trace))
        if excerpt is not None:
            # Verify the sole intervention against the frozen counterpart, including its original packet.
            baseline = read_json(PAIR / arm / "dispatch.json")
            baseline["source"][GUIDE.name] = source[GUIDE.name]
            if actual != baseline:
                raise ValueError(f"Indexed run differs from the paired starter for {arm}")
            # Keep the budget audit above and the raw meters, without another cost report.
            for key in ("charged", "output", "seconds"):
                del result[key]
            result["indexReadLines"] = list(guide_reads(trace, required=excerpt))
            result["traceSha256"] = sha(trace)
        else:
            result["inputGrowth"] = input_growth(intervals(list(trace_events(trace)), {}))
            if sum(result["inputGrowth"].values()) + result["output"] != result["charged"]:
                raise ValueError(f"Growth attribution does not reconcile for {arm}")
        control = run / "control"
        result["withoutRefundDelivery"] = check_control(
            read_json(control / "pending.json"), read_json(control / "pending.attempts.json"))
        results.append(result)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--indexed", action="store_true", help="Use the complete printed capability index")
    commands = parser.add_subparsers(dest="action", required=True)
    stage = commands.add_parser("prepare")
    stage.add_argument("starter", type=Path)
    stage.add_argument("destination", type=Path)
    stage.add_argument("tools", type=Path)
    replay = commands.add_parser("rebuild", help="Reconstruct both frozen submissions")
    replay.add_argument("parents", type=Path)
    replay.add_argument("packages", type=Path)
    replay.add_argument("delivery", type=Path)
    replay.add_argument("tools", type=Path)
    replay.add_argument("destination", type=Path)
    audit = commands.add_parser("audit")
    audit.add_argument("report", type=Path)
    args = parser.parse_args()
    selected = INDEXED if args.indexed else PAIR
    if args.action == "prepare":
        prepare(args.starter.resolve(), args.destination.resolve(), args.tools.resolve(), pair=selected)
    elif args.action == "rebuild":
        reconstruct(args.parents, args.packages, args.delivery, args.tools, args.destination.resolve(), pair=selected)
    else:
        dump(args.report, audit_pair(pair=selected))
