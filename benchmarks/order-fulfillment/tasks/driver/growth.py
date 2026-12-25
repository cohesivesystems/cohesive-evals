"""Prepare independent growth-budget turns from the pinned cancellation and picking checkpoints."""

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

from author_database import carried_database
from author_environment import TESTS, TEMPLATE, add_tests, smoke
from cohesive_evals.harness.budget import GROWTH, uncached
from calibration import (HERE, checked_session, followup, grade_summary, measurements,
                         submitted_result, verify_dependencies)
from calibration_checkpoints import ARMS, STAGES, apply_patch, prepare_tools
from cohesive_evals.evidence import dump, read_json, sha, trace_events
from discovery import check
from grade import get
from grade_release import compiled_host, serve
from isolation import inspect_inputs
from participant import files
from sdk_release import checked, upgrade
from transcripts import intervals

ROOT = HERE / "evidence/growth-01"
BASE = HERE / "evidence/budget-02"


@dataclass(frozen=True)
class Trial:
    """Immutable SDK and task selection for a growth rehearsal."""

    root: Path
    sdk: str
    manifest: str
    tools: str
    stages: tuple[str, ...] = STAGES
    exporter_patch: Path | None = None


ORIGINAL = Trial(ROOT, "138e358888c95d322a95c2b4c50429fca1c16102",
                 "1590cee931ed65ab7f36823576f80aec804814636eb4a30fb16c62dd7864114b",
                 "d7ffc5dab23af820ab2e5c0e4a558f81f8a9423ef68aabed4b55f5976f1bd2e6")
REPEAT = Trial(ROOT.with_name("growth-02"), "d819b591851589ed39690b035981e9df55c00b48",
               "4cdea771a0d9906bcc05db2a193431b3865b0410e6f074569a690f16919dd923",
               "cdbcb682d130ab221432d15f06dd5bafa5d3486d5b25474d49ae633fa5272bc6",
               ("remainder",), ROOT.with_name("growth-02") / "export.patch")


INTEGRATED = Trial(ROOT.with_name("growth-05"), "c9dccdfb0292ab3e6c659df1fc62336bb5a13c60",
                   "dccb22ca96addca0c84f4d9d7cd529e130733ca3f010343149e242716c113835",
                   "75fcf7443b5982b1f214e7821a870c6d6419602cca228b65588a4f653f2060af",
                   exporter_patch=REPEAT.exporter_patch)


def example(trial):
    """Use the same admitted example, changing only its two package version pins."""
    return (ROOT / "COHESIVE-EXAMPLE.md").read_text().replace(ORIGINAL.sdk[:8], trial.sdk[:8])


def match_checkpoints(pins, trial):
    """Check a follow-up against #153, allowing SDK upgrades and explicitly archived task packets."""
    original = read_json(ROOT / "inputs.json")
    for key in ("execServer", "image", "policy", "limit", "wallSeconds"):
        if pins[key] != original[key]:
            raise ValueError(f"Changed trial setting: {key}")
    for stage in trial.stages:
        old = original["stages"][stage]
        new = pins["stages"][stage]
        packet = trial.root / f"{stage}-task.md"
        expected_packet = sha(packet) if packet.is_file() else old["packetSha256"]
        if new["packetSha256"] != expected_packet:
            raise ValueError(f"Changed task packet for {stage}")
        if new["arms"]["conventional"] != old["arms"]["conventional"]:
            raise ValueError(f"Changed conventional checkpoint for {stage}")
        for arm in ("cohesive", "cohesive-mcp"):
            prior, current = old["arms"][arm], new["arms"][arm]
            if prior["databaseSha256"] != current["databaseSha256"]:
                raise ValueError(f"Changed starting database for {stage}/{arm}")
            expected = {name.replace(ORIGINAL.sdk[:8], trial.sdk[:8]): digest
                        for name, digest in prior["source"].items()}
            if expected.keys() != current["source"].keys():
                raise ValueError(f"Changed file inventory for {stage}/{arm}")
            for name, digest in expected.items():
                if name.startswith("packages/Cohesive.") or name.endswith("packages.lock.json"):
                    continue
                if name in ("COHESIVE-EXAMPLE.md", "src/Fulfillment.Application/Fulfillment.Application.csproj"):
                    continue
                if current["source"][name] != digest:
                    raise ValueError(f"Changed authored source for {stage}/{arm}: {name}")


def discovery_evidence(events):
    """Count observed topic responses and XML lookups without assigning individual tool token costs."""
    headings = ("# Atomic changes across mapped PostgreSQL rows", "# Machine-bound transitions and retries",
                "# Discover and export typed queries")
    result = dict(mcpTopics=[], scopedChecks=[], packageGuides=[], xmlSearches=[])
    for line, event in enumerate(events, 1):
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] == "commandExecution":
            output = item.get("aggregatedOutput") or ""
            if any(heading in output for heading in headings):
                result["packageGuides"].append(line)
            if "<member name=" in output:
                result["xmlSearches"].append(line)
        elif item["type"] == "mcpToolCall" and item["status"] == "completed":
            args = item["arguments"]
            if item["tool"] == "learn" and args.get("topic"):
                result["mcpTopics"].append(dict(line=line, topic=args["topic"]))
            if item["tool"] == "check" and args.get("id"):
                result["scopedChecks"].append(dict(line=line, id=args["id"]))
    return result


def prepare(source, feed, out, trial=ORIGINAL, *, server_feed=None):
    """Validate the prior sources, upgrade both native arms together and admit each cold workspace."""
    prior = read_json(BASE / "inputs.json")
    image = read_json(HERE / "evidence/environment-01/environment.json")["image"]
    manifest = checked(feed / "dependency-manifest.json", trial.manifest)
    if read_json(manifest)["sourceRevision"] != trial.sdk:
        raise ValueError("Unexpected SDK revision")
    plan = dict(sdk=trial.sdk, manifest=trial.manifest, tools=trial.tools, execServer=prior["execServer"],
                policy=GROWTH.name, limit=GROWTH.limit, wallSeconds=2700, image=image, stages={})
    out.mkdir(parents=True, exist_ok=False)
    for stage in trial.stages:
        old = prior["stages"][stage]
        root = out / stage
        root.mkdir()
        original_task = checked(source / stage / "task.md", old["packetSha256"])
        task = trial.root / f"{stage}-task.md"
        shutil.copyfile(task if task.exists() else original_task, root / "task.md")
        entry = dict(packetSha256=sha(root / "task.md"), arms={})
        plan["stages"][stage] = entry
        for arm in ARMS:
            work = root / arm / "work"
            seed = root / "evidence" / arm
            seed.mkdir(parents=True)
            parent = old["arms"][arm]
            digest = parent["databaseSha256"]
            archive = seed / "database.dump"
            shutil.copyfile(checked(source / stage / "evidence" / arm / "database.dump", digest), archive)
            if arm == "cohesive-mcp":
                shutil.copytree(root / "cohesive/work", work)
            else:
                shutil.copytree(source / stage / arm / "work", work, symlinks=True)
                if any(p.is_symlink() for p in work.rglob("*")) or files(work) != parent["source"]:
                    raise ValueError(f"Unexpected parent at {stage}/{arm}")
                if arm == "cohesive":
                    project = work / "src/Fulfillment.Application/Fulfillment.Application.csproj"
                    expected = project.read_bytes().replace(prior["sdk"][:8].encode(), trial.sdk[:8].encode())
                    upgrade(work, feed, prior["sdk"][:8], trial.manifest)
                    if project.read_bytes() != expected:
                        raise ValueError("SDK upgrade changed the project beyond package versions")
                    (work / "COHESIVE-EXAMPLE.md").write_text(example(trial))
                add_tests(work)
            observed = files(work)
            isolation = inspect_inputs(work.parent, "work", observed, image=image)
            smoke(work, image, archive, digest)
            if arm == "cohesive":
                entry["example"] = check(work, image, work / "COHESIVE-EXAMPLE.md")
            record = dict(arm=arm, databaseSha256=digest, source=observed, authorImage=image, isolation=isolation)
            dump(seed / "checkpoint.json", record)
            entry["arms"][arm] = record
            print(stage, arm, "ready", flush=True)
        if entry["arms"]["cohesive-mcp"] != dict(entry["arms"]["cohesive"], arm="cohesive-mcp"):
            raise ValueError("Different native inputs")
    verify_dependencies(plan, trial.stages)
    prepare_tools(out / trial.stages[0] / "cohesive/work", source / "tools/cohesive-mcp", feed, out / "tools",
                  manifest_hash=trial.manifest, tools_hash=trial.tools, server_feed=server_feed)
    if trial.exporter_patch:
        apply_patch(out / "tools/cohesive-mcp", trial.exporter_patch)
    plan["exporter"] = files(out / "tools/cohesive-mcp/Development")
    plan["server"] = sha(out / "tools/host-only/server/Cohesive.Adapters.Mcp.Development.dll")
    if trial != ORIGINAL:
        match_checkpoints(plan, trial)
    dump(out / "inputs.json", plan)


def ranked_sdk_trial():
    """Reuse the neutral packet and the published replay SDK without copying a solution."""
    neutral = ROOT.with_name("growth-08")
    pins = read_json(ROOT.with_name("growth-09") / "pins.json")
    checked(neutral / "inputs.json", pins["parentInputsSha256"])
    sdk = read_json(neutral / "typed-replay/manifest.json")["sdk"]
    if pins["parent"] != neutral.name or pins["sdk"] != sdk:
        raise ValueError("Unexpected ranked trial parent or SDK")
    trial = Trial(neutral, sdk["sourceRevision"], sdk["manifestSha256"], sdk["toolsSha256"],
                  ("ranked",), REPEAT.exporter_patch)
    return trial, pins


def verify_ranked_sdk_inputs(ready, trial, pins):
    """Check staged bytes against the original dispatches and the preregistered dependency change."""
    parent = read_json(trial.root / "inputs.json")
    checked(ready / "ranked/task.md", parent["taskSha256"])
    checked(ready / "tools/host-only/server/Cohesive.Adapters.Mcp.Development.dll", parent["serverDll"])
    if files(ready / "tools/cohesive-mcp/Development") != pins["exporter"]:
        raise ValueError("Changed semantic exporter")
    for arm in ARMS:
        prior = trial.root / "ranked" / arm / "dispatch.json"
        dispatch = read_json(checked(prior, parent["dispatchSha256"][arm]))
        seed = ready / "ranked/evidence" / arm
        checked(seed / "database.dump", dispatch["databaseSha256"])
        # Preserve every instruction and setting, including arm-specific refresh guidance.
        # The expected hashes were frozen before dispatch, independently of the new build.
        source = files(ready / "ranked" / arm / "work")
        if arm == "conventional" and source != dispatch["source"]:
            raise ValueError("Changed conventional control")
        dispatch["source"] = source
        encoded = (json.dumps(dispatch, indent=2) + "\n").encode()
        if hashlib.sha256(encoded).hexdigest() != pins["dispatchSha256"][arm]:
            raise ValueError(f"Changed ranked inputs for {arm}")


def check_ranked_controller(trial):
    """Reject a changed host CLI before preparing workspaces or consuming any author turn."""
    parent = read_json(trial.root / "inputs.json")
    actual = subprocess.check_output(["codex", "--version"], text=True).strip()
    for arm in ARMS:
        path = trial.root / "ranked" / arm / "dispatch.json"
        expected = read_json(checked(path, parent["dispatchSha256"][arm]))["controller"]
        if actual != expected:
            raise ValueError(f"Ranked trial requires {expected} on PATH, found {actual}")


def prepare_ranked_sdk(source, feed, server_feed, binary, out):
    """Require cold isolation, original HTTP observations and the unchanged discovery treatment."""
    trial, pins = ranked_sdk_trial()
    parent = read_json(trial.root / "inputs.json")
    check_ranked_controller(trial)
    checked(binary, pins["execServer"])
    checked(trial.root / "ranked-task.md", parent["taskSha256"])
    server = read_json(server_feed / "dependency-manifest.json")
    if server["sourceRevision"] != parent["serverRevision"]:
        raise ValueError("Different MCP release")
    package = f"Cohesive.Adapters.Mcp.Development.{server['packageVersion']}.nupkg"
    checked(server_feed / package, parent["serverPackage"])
    prepare(source, feed, out, trial, server_feed=server_feed)
    verify_ranked_sdk_inputs(out, trial, pins)
    verify_starts(out, trial)


def verify_starts(ready, trial=ORIGINAL):
    """Compare HTTP state on fresh restores with the independently saved starting observations."""
    for stage in trial.stages:
        for arm in ("conventional", "cohesive"):
            root = ready / stage
            seed = root / "evidence" / arm
            digest = read_json(seed / "checkpoint.json")["databaseSha256"]
            with compiled_host(root / arm / "work") as (host, build):
                build.check_returncode()
                with carried_database(host, seed / "database.dump", digest), serve(host):
                    observed = dict(shipping=list(get(host, "/orders/legacy/shipping")),
                                    available=get(host, "/inventory/widget")[1]["available"],
                                    balance=list(get(host, "/orders/legacy/reservation-balance")),
                                    page=list(get(host, "/locations/A/pick-list")))
                    if observed != read_json(ROOT / f"{stage}-{arm}-start.json"):
                        raise ValueError(f"Unexpected starting behavior at {stage}/{arm}")


def report(trial=ORIGINAL):
    """Recompute both meters and validate the SDK, example and reference fixture for every arm."""
    pins = read_json(trial.root / "inputs.json")
    previous = read_json(BASE / "inputs.json")
    if (pins["sdk"], pins["manifest"], pins["tools"]) != (trial.sdk, trial.manifest, trial.tools):
        raise ValueError("Unexpected SDK or host tools")
    if pins["execServer"] != previous["execServer"]:
        raise ValueError("Unexpected execution server")
    if pins["image"] != read_json(HERE / "evidence/environment-01/environment.json")["image"]:
        raise ValueError("Different author environment")
    for stage, entry in pins["stages"].items():
        if entry["example"] != "Offline checks passed.":
            raise ValueError(f"Unverified guide at {stage}")
        for arm, seed in entry["arms"].items():
            guide = None if arm == "conventional" else hashlib.sha256(example(trial).encode()).hexdigest()
            if seed["authorImage"] != pins["image"] or seed["source"].get("COHESIVE-EXAMPLE.md") != guide:
                raise ValueError(f"Image or guide drift at {stage}/{arm}")
            for name in ("Fulfillment.Tests.csproj", "Program.cs", "README.md"):
                if seed["source"][str(TESTS / name)] != sha(TEMPLATE / name):
                    raise ValueError(f"Different test starter at {stage}/{arm}")
            if arm != "cohesive-mcp":
                expected = previous["stages"][stage]["arms"][arm]["observed"]
                if read_json(ROOT / f"{stage}-{arm}-start.json") != expected:
                    raise ValueError(f"Starting observation drift at {stage}/{arm}")
    if trial != ORIGINAL:
        match_checkpoints(pins, trial)
    result = followup(trial.root, policy=GROWTH, guidance=BASE, stages=trial.stages)
    for row in result["sessions"]:
        row["uncachedPlusOutput"] = uncached(row["usage"])
        if row["task"] == "remainder":
            folder = trial.root / row["task"] / row["arm"]
            if trial == REPEAT:
                row["discovery"] = discovery_evidence(trace_events(folder / "events.jsonl.gz"))
                row["inputGrowth"] = row["charged"] - row["usage"]["outputTokens"]
            eligibility = read_json(folder / "eligibility.json")
            if eligibility.get("kind") == "assertion":
                # The control stops on its first failure. The secondary run records structured values.
                failure = read_json(folder / "eligibility-recheck.json")
                observed = (failure["assertion"], failure["actual"], failure["expected"])
                if failure["kind"] != "behavioral" or eligibility["detail"] != str(observed):
                    raise ValueError("Mismatched eligibility reproduction")
                row["eligibilityFailure"] = failure
            else:
                row["eligibilityChecks"] = len(eligibility["checks"])
            row["rollback"] = read_json(folder / "rollback.json")
    return result


def mcp_calls(events):
    """Pair MCP sizes with the following usage update without assigning token cost to a tool."""
    rows = intervals(events, {})
    calls = []
    for index, row in enumerate(rows):
        for item in row["actions"]:
            if item["type"] != "mcpToolCall":
                continue
            call = {key: item[key] for key in ("line", "tool", "limit", "characters", "failed", "snapshotFollowup")}
            call["update"] = row["update"]
            if item["tool"] == "sdk":
                lookup = events[item["line"] - 1]["params"]["item"]
                call["query"] = lookup["arguments"].get("query")
                if not item["failed"]:
                    payload = lookup["result"]["structuredContent"]
                    call["serverVersion"] = payload["serverVersion"]
                    call["matches"] = payload["result"]["total"]
            if item["tool"] == "workspace" and index + 1 < len(rows):
                call["nextInputGrowth"] = rows[index + 1]["inputGrowth"]
            calls.append(call)
    return calls


def server_report(*, sdk_lookup=False):
    """Check a server-only trial against the original dispatch and compare with its predecessor."""
    compact = REPEAT.root.with_name("growth-03")
    root = REPEAT.root.with_name("growth-04") if sdk_lookup else compact
    pins = read_json(root / "inputs.json")
    parent = REPEAT.root / "inputs.json"
    stage, arm = "remainder", "cohesive-mcp"
    if (pins["parentSha256"] != sha(parent) or pins["parent"] != REPEAT.root.name
            or (pins["task"], pins["arm"]) != (stage, arm) or pins["applicationSdk"] != REPEAT.sdk
            or (pins["policy"], pins["limit"], pins["wallSeconds"]) != (GROWTH.name, GROWTH.limit, 2700)):
        raise ValueError("Changed parent, task or authoring conditions")
    plan = read_json(parent)["stages"][stage]
    folder = root / stage / arm
    previous = (compact if sdk_lookup else REPEAT.root) / stage / arm
    if pins.get("additionalTool") != ("sdk" if sdk_lookup else None):
        raise ValueError("Wrong tool inventory for this trial")
    launch = read_json(root / "launch-audit.json")
    if (launch["serverPackage"] != pins["serverPackage"] or launch["serverDll"] != pins["serverDll"]
            or not launch["sameContainerOptions"] or launch["verifiedServerFiles"] <= 0):
        raise ValueError("Launched MCP server differs from the pinned package")
    if not sha(folder / "dispatch.json") == sha(previous / "dispatch.json") == launch["dispatchSha256"]:
        raise ValueError("Dispatch differs from the original MCP session")
    session = checked_session(root, stage, arm, plan, HERE.parent / stage / "task.md", GROWTH, BASE,
                              sdk_lookup=sdk_lookup)
    counts = measurements(folder, arm, session, GROWTH)
    events = list(trace_events(folder / "events.jsonl.gz"))
    calls = mcp_calls(events)
    # A completed lookup with zero matches is different from a failed tool call.
    version = "0.1.0-eval." + pins["serverRevision"][:8]
    if any(call.get("serverVersion", version) != version for call in calls):
        raise ValueError("SDK lookup answered from a different server version")
    if len(calls) != counts["mcp"]:
        raise ValueError("Missing MCP calls")
    return dict(inputsSha256=sha(root / "inputs.json"), launchSha256=sha(root / "launch-audit.json"),
                stop=session["stop"], seconds=session["elapsedSeconds"],
                **counts, inputGrowth=counts["charged"] - session["usage"]["outputTokens"],
                output=session["usage"]["outputTokens"], calls=calls, discovery=discovery_evidence(events),
                previousCalls=mcp_calls(list(trace_events(previous / "events.jsonl.gz"))),
                submittedTests=submitted_result(folder), grade=grade_summary(folder / "grade.json"),
                eligibility=read_json(folder / "eligibility.json"), rollback=read_json(folder / "rollback.json"),
                offline=read_json(folder / "offline.json"),
                evidence={p.name: sha(p) for p in sorted(folder.iterdir()) if p.is_file()})


RANKED_REPORTS = {
    "ranked-lookup-report": ("growth-06", "growth-05"),
    "ranked-grouped-report": ("growth-07", "growth-06"),
    "ranked-neutral-report": ("growth-08", "growth-07"),
}


def ranked_lookup_report(cohort, predecessor):
    """Check each ranked dispatch against its pinned predecessor and audit the frozen results."""
    root = INTEGRATED.root.with_name(cohort)
    parent = INTEGRATED.root.with_name(predecessor)
    pins = read_json(root / "inputs.json")
    baseline = INTEGRATED.root / "inputs.json"
    previous = read_json(baseline)
    if (pins["parent"] != parent.name or pins["parentInputsSha256"] != sha(parent / "inputs.json")
            or pins["applicationSdk"] != previous["sdk"]
            or (pins["tokenPolicy"], pins["limit"], pins["wallSeconds"]) != (GROWTH.name, GROWTH.limit, 2700)):
        raise ValueError("Different ranked checkpoint or budget")
    launch = read_json(root / "launch.json")
    if (launch["packageSha256"] != pins["serverPackage"] or launch["serverDll"] != pins["serverDll"]
            or not launch["matchedPriorOptions"] or launch["verifiedFiles"] <= 0):
        raise ValueError("Unverified MCP deployment")
    original = HERE.parent / "ranked/task.md"
    packet = root / "ranked-task.md" if cohort == "growth-08" else original
    parent_pins = read_json(parent / "inputs.json")
    if packet != original:
        # A wording trial keeps the published server, complete example and all other settings fixed.
        expected = parent_pins | dict(parent=parent.name, parentInputsSha256=sha(parent / "inputs.json"),
            dispatchSha256=pins["dispatchSha256"], taskSha256=sha(packet), previousTaskSha256=sha(original))
        if pins != expected or launch != read_json(parent / "launch.json"):
            raise ValueError("Neutral trial changed a non-task setting")
    before = {r["arm"]: r for r in read_json(parent / "report.json")["sessions"] if r.get("task", "ranked") == "ranked"}
    rows = []
    for arm in ARMS:
        folder = root / "ranked" / arm
        dispatch = folder / "dispatch.json"
        prior_dispatch = parent / "ranked" / arm / dispatch.name
        prior_hash = parent_pins["dispatchSha256"][arm] if packet != original else pins["dispatchSha256"][arm]
        if sha(dispatch) != pins["dispatchSha256"][arm] or sha(prior_dispatch) != prior_hash:
            raise ValueError(f"Unpinned dispatch for {arm}")
        expected = read_json(prior_dispatch)
        old_prompt = GROWTH.prompt(original.read_text())
        if not expected["packet"].startswith(old_prompt):
            raise ValueError(f"Unexpected prior task for {arm}")
        expected["packet"] = GROWTH.prompt(packet.read_text()) + expected["packet"][len(old_prompt):]
        if read_json(dispatch) != expected:
            raise ValueError(f"Changed dispatch for {arm}")
        rows.append(ranked_measurements(root, arm, previous["stages"]["ranked"], packet, pins,
                                        before[arm]["charged"]))
    return dict(inputsSha256=sha(root / "inputs.json"), launchSha256=sha(root / "launch.json"), sessions=rows)


def received_index(content, expected):
    """Match server guidance exactly while allowing refreshed export counts to change."""
    result = content.get("result")
    if not isinstance(result, dict):
        return False
    entries = result.get("authoringCapabilities")
    if not isinstance(entries, list) or len(entries) != len(expected):
        return False
    for actual, pinned in zip(entries, expected, strict=True):
        if not isinstance(actual, dict):
            return False
        count = actual.get("exportedCount")
        if type(count) is not int or count < 0 or actual != (pinned | {"exportedCount": count}):
            return False
    return bool(entries)


def lookup_measurement(item, content, version):
    """Keep failed calls, empty pages and related signatures separate. Reject unpinned results."""
    args = item["arguments"]
    observed = dict(symbol=args.get("symbol"), requestedLimit=args.get("limit"), resultCount=None)
    if item["status"] != "completed" or content.get("result") is None:
        return observed
    result = content["result"]
    items = result["items"]
    related = result.get("related", [])
    if any(entry["version"] != version for entry in items + related):
        raise ValueError("Lookup did not return the pinned SDK")
    observed.update(resultCount=len(items), versions=sorted({entry["version"] for entry in items}))
    if content.get("changedInputs"):
        observed["changedInputs"] = content["changedInputs"]
    # Older servers returned only the exact page. Preserve their recorded report format.
    if "related" in result:
        observed["related"] = [entry["signature"] for entry in related]
    return observed


def ranked_measurements(root, arm, plan, packet, pins, previous_charge):
    """Reconcile a frozen dispatch with its trace, tool responses, independent grades and prior charge."""
    folder = root / "ranked" / arm
    session = checked_session(root, "ranked", arm, plan, packet, GROWTH, BASE,
                              pinned_tools=pins["tools"] if pins.get("matchedExceptLookup") else None)
    counts = measurements(folder, arm, session, GROWTH)
    if arm == "cohesive-mcp" and session["tools"]["cohesive"] != pins["tools"]:
        raise ValueError("Changed MCP tool inventory")
    calls = []
    for line, event in enumerate(trace_events(folder / "events.jsonl.gz"), 1):
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] != "mcpToolCall":
            continue
        call = dict(tool=item["tool"], status=item["status"])
        if "initialAuthoringCapabilities" in pins:
            call["line"] = line
        content = (item.get("result") or {}).get("structuredContent") or {}
        if item["tool"] == "learn":
            call["topic"] = item["arguments"].get("topic")
            digest = hashlib.sha256(content.get("content", "").encode()).hexdigest()
            call["receivedExample"] = digest == pins["responseSha256"]
        elif item["tool"] == "workspace" and "initialAuthoringCapabilities" in pins:
            call["receivedIndex"] = (
                item["status"] == "completed" and received_index(content, pins["initialAuthoringCapabilities"])
            )
            if call["receivedIndex"]:
                entries = content["result"]["authoringCapabilities"]
                call["exportedCounts"] = {entry["kind"]: entry["exportedCount"] for entry in entries}
        elif item["tool"] == "lookup":
            version = "0.1.0-eval." + pins["sdk"]["sourceRevision"][:8]
            call.update(lookup_measurement(item, content, version))
        calls.append(call)
    if len(calls) != counts["mcp"]:
        raise ValueError("Inconsistent MCP call count")
    output = session["usage"]["outputTokens"]
    return dict(
        arm=arm, stop=session["stop"], seconds=session["elapsedSeconds"], **counts,
        inputGrowth=counts["charged"] - output, output=output, previousCharge=previous_charge,
        calls=calls, grade=grade_summary(folder / "grade.json"),
        retainedCancellation=grade_summary(folder / "cancellation.json"),
        offline=read_json(folder / "offline.json"), submittedTests=submitted_result(folder),
        evidence={p.name: sha(p) for p in sorted(folder.iterdir()) if p.is_file()},
    )


def ranked_sdk_report():
    """Compare the typed SDK trial with the original neutral sessions under their pinned dispatches."""
    trial, pins = ranked_sdk_trial()
    root = trial.root.with_name("growth-09")
    parent = read_json(trial.root / "inputs.json")
    inputs = read_json(root / "inputs.json")
    match_checkpoints(inputs, trial)
    verify_dependencies(inputs, trial.stages)
    if (inputs["sdk"], inputs["manifest"], inputs["tools"]) != (trial.sdk, trial.manifest, trial.tools):
        raise ValueError("Unexpected ranked SDK release")
    if inputs["server"] != parent["serverDll"] or inputs["exporter"] != pins["exporter"]:
        raise ValueError("Unexpected semantic server or exporter")
    packet = checked(trial.root / "ranked-task.md", parent["taskSha256"])
    before = ranked_lookup_report("growth-08", "growth-07")
    if before != read_json(trial.root / "report.json"):
        raise ValueError("Original neutral report did not reproduce")
    plan = inputs["stages"]["ranked"]
    if set(inputs["stages"]) != {"ranked"} or plan["example"] != "Offline checks passed.":
        raise ValueError("Missing ranked starter qualification")
    rows = []
    for previous in before["sessions"]:
        arm = previous["arm"]
        folder = root / "ranked" / arm
        checked(folder / "dispatch.json", pins["dispatchSha256"][arm])
        row = ranked_measurements(root, arm, plan, packet, parent, previous["charged"])
        # The additional scenario starts from its own restore and never changes the primary grade.
        row["exclusions"] = grade_summary(folder / "exclusions.json")
        row["previousExclusions"] = grade_summary(root / "previous-exclusions" / f"{arm}.json")
        rows.append(row)
    return dict(inputsSha256=sha(root / "inputs.json"), pinsSha256=sha(root / "pins.json"),
                previousReportSha256=sha(trial.root / "report.json"), sessions=rows)


def ranked_composite_report():
    """Replay the single MCP trace against the unchanged typed SDK dispatch and its prior grade."""
    arm = "cohesive-mcp"
    root = ROOT.with_name("growth-10")
    prior = ROOT.with_name("growth-09")
    neutral = ROOT.with_name("growth-08")
    pins = read_json(root / "pins.json")
    baseline = read_json(checked(prior / "pins.json", pins["parentPinsSha256"]))
    inputs = read_json(checked(prior / "inputs.json", pins["parentInputsSha256"]))
    guide = read_json(neutral / "inputs.json")
    fixed = ("sdk", "execServer", "containerOptions", "exporter")
    if pins["parent"] != prior.name or any(pins[key] != baseline[key] for key in fixed):
        raise ValueError("Changed parent, SDK or controller configuration")
    if pins["tools"] != guide["tools"] or pins["topic"] != guide["topic"]:
        raise ValueError("Changed MCP tool inventory or topic")
    if pins["dispatchSha256"] != {arm: baseline["dispatchSha256"][arm]}:
        raise ValueError("Expected only the prior MCP dispatch")
    return single_mcp_report(root, prior, inputs, pins, ranked_sdk_report())


def upgraded_dispatch(prior, inputs, sdk, baseline, server):
    """Validate checkpoint continuity and compute the dispatch hash allowing only SDK source changes."""
    neutral = ROOT.with_name("growth-08")
    trial = Trial(neutral, sdk["sourceRevision"], sdk["manifestSha256"], sdk["toolsSha256"],
                  ("ranked",), REPEAT.exporter_patch)
    match_checkpoints(inputs, trial)
    verify_dependencies(inputs, trial.stages)
    if (inputs["sdk"], inputs["manifest"], inputs["tools"]) != (trial.sdk, trial.manifest, trial.tools):
        raise ValueError("Unexpected ranked SDK")
    if inputs["server"] != server or inputs["exporter"]["Program.cs"] != baseline["exporter"]["Program.cs"]:
        raise ValueError("Changed MCP server or exporter source")
    # Only the participant dependency inventory may differ in the author dispatch.
    expected = read_json(prior / "ranked/cohesive-mcp/dispatch.json")
    expected["source"] = inputs["stages"]["ranked"]["arms"]["cohesive-mcp"]["source"]
    encoded = (json.dumps(expected, indent=2) + "\n").encode()
    return {"cohesive-mcp": hashlib.sha256(encoded).hexdigest()}


def ranked_sums_report():
    """Compare the fresh integer SDK turn with the original MCP author, excluding the later replay."""
    root = ROOT.with_name("growth-11")
    prior = ROOT.with_name("growth-10")
    pins = read_json(root / "pins.json")
    baseline = read_json(checked(prior / "pins.json", pins["parentPinsSha256"]))
    replay = read_json(checked(prior / "typed-replay/manifest.json", pins["parentInputsSha256"]))
    inputs = read_json(root / "inputs.json")
    sdk = replay["sdk"]
    dispatch = upgraded_dispatch(prior, inputs, sdk, baseline, baseline["serverDll"])
    expected_pins = baseline | dict(
        parent=prior.name, parentPinsSha256=sha(prior / "pins.json"),
        parentInputsSha256=sha(prior / "typed-replay/manifest.json"),
        sdk=sdk, exporter=inputs["exporter"], dispatchSha256=dispatch)
    if pins != expected_pins:
        raise ValueError("Changed MCP treatment or participant settings")
    report = single_mcp_report(root, prior, inputs, pins, ranked_composite_report())
    return dict(inputsSha256=sha(root / "inputs.json"), **report)


def ranked_index_report():
    """Check the workspace-only intervention against the frozen integer SDK author session."""
    root = ROOT.with_name("growth-12")
    prior = ROOT.with_name("growth-11")
    pins = read_json(root / "pins.json")
    baseline = read_json(checked(prior / "pins.json", pins["parentPinsSha256"]))
    inputs = read_json(checked(prior / "inputs.json", pins["parentInputsSha256"]))
    # Only the MCP deployment and its workspace response change. Reuse the exact dispatch.
    changed = {"parent", "parentPinsSha256", "parentInputsSha256", "serverRevision",
               "serverPackage", "serverTreeSha256", "serverDll", "matchedToolSchemasAndDescriptions"}
    if pins["parent"] != prior.name or any(pins.get(key) != value for key, value in baseline.items()
                                           if key not in changed):
        raise ValueError("Changed fixed MCP trial settings")
    if not pins["matchedExceptWorkspaceOutputSchema"] or pins["serverDll"] == inputs["server"]:
        raise ValueError("Expected an upgraded workspace server with the same tool inputs")
    return single_mcp_report(root, prior, inputs, pins, ranked_sums_report())


def ranked_mappings_report():
    """Reconcile the combined mapping and lookup change with the prior workspace index session."""
    root = ROOT.with_name("growth-13")
    prior = ROOT.with_name("growth-12")
    pins = read_json(root / "pins.json")
    baseline = read_json(checked(prior / "pins.json", pins["parentPinsSha256"]))
    checked(prior / "report.json", pins["parentReportSha256"])
    inputs = read_json(root / "inputs.json")
    dispatch = upgraded_dispatch(prior, inputs, pins["sdk"], baseline, pins["serverDll"])
    # Keep the prior topic and index, including their exact version-independent content.
    baseline.pop("matchedExceptWorkspaceOutputSchema")
    changed = {"serverRevision", "serverDll", "serverPackage", "serverTreeSha256", "sdk",
               "parentPinsSha256", "parentReportSha256", "probeSha256"}
    expected = baseline | {key: pins[key] for key in changed}
    expected.update(parent=prior.name, exporter=inputs["exporter"], dispatchSha256=dispatch,
                    matchedExceptLookup=True, tools=sorted([*baseline["tools"], "lookup"]))
    if pins != expected:
        raise ValueError("Unexpected change to the ranked lookup treatment")
    probe = read_json(checked(root / "lookup-probe.json", pins["probeSha256"]))
    version = "0.1.0-eval." + inputs["sdk"][:8]
    if not probe or any(example["first"]["version"] != version for example in probe):
        raise ValueError("Preflight returned a different SDK version")
    report = single_mcp_report(root, prior, inputs, pins, ranked_index_report())
    return dict(inputsSha256=sha(root / "inputs.json"), **report)


def ranked_related_report():
    """Check the new lookup schema and compare the exact same dispatch with the prior MCP session."""
    root = ROOT.with_name("growth-14")
    prior = ROOT.with_name("growth-13")
    pins = read_json(root / "pins.json")
    baseline = read_json(checked(prior / "pins.json", pins["parentPinsSha256"]))
    inputs = read_json(checked(prior / "inputs.json", pins["parentInputsSha256"]))
    checked(prior / "report.json", pins["parentReportSha256"])
    changed = {"parentPinsSha256", "parentInputsSha256", "parentReportSha256", "probeSha256",
               "serverRevision", "serverDll", "serverPackage", "serverTreeSha256"}
    expected = baseline | {key: pins[key] for key in changed}
    expected["parent"] = prior.name
    if pins != expected or pins["serverDll"] == inputs["server"]:
        raise ValueError("Expected only a lookup server change")
    probe = read_json(checked(root / "lookup-probe.json", pins["probeSha256"]))
    check_lookup_probe(probe, inputs)
    return single_mcp_report(root, prior, inputs, pins, ranked_mappings_report())


def check_lookup_probe(probe, inputs):
    """Check the packaged server's page bounds and pinned exact and related SDK signatures."""
    limit = probe["properties"]["limit"]
    if (limit["minimum"], limit["maximum"], limit["default"]) != (1, 10, 6):
        raise ValueError("Unexpected lookup page bounds")
    version = "0.1.0-eval." + inputs["sdk"][:8]
    example = lookup_measurement(dict(arguments=dict(symbol=probe["symbol"]), status="completed"), probe, version)
    if example["symbol"] != "ReadTable" or example["resultCount"] != 2 or not any(
        "PostgresPersistenceBindings.ReadTables(" in name for name in example["related"]
    ):
        raise ValueError("Missing related method in preflight")


def checked_ranked_upgrade(root, prior, *, joint_release=False):
    """Check the previous trace, new dependency pins, fixed dispatch and lookup controls."""
    pins = read_json(root / "pins.json")
    baseline = read_json(checked(prior / "pins.json", pins["parentPinsSha256"]))
    checked(prior / "report.json", pins["parentReportSha256"])
    inputs = read_json(root / "inputs.json")
    dispatch = upgraded_dispatch(prior, inputs, pins["sdk"], baseline, pins["serverDll"])
    changed = {"serverRevision", "serverDll", "serverPackage", "serverTreeSha256", "sdk",
               "parentPinsSha256", "parentReportSha256", "probeSha256"}
    expected = baseline | {key: pins[key] for key in changed}
    expected.update(parent=prior.name, exporter=inputs["exporter"], dispatchSha256=dispatch)
    if joint_release:
        expected["parentInputsSha256"] = sha(prior / "inputs.json")
        if pins["serverRevision"] != inputs["sdk"]:
            raise ValueError("MCP and SDK revisions differ")
    if pins != expected or any(pins[key] == baseline[key] for key in ("sdk", "serverDll")):
        raise ValueError("Expected the SDK and lookup upgrades with fixed author settings")

    # Neither control is an author call or a scored submission.
    probe = read_json(checked(root / "lookup-probe.json", pins["probeSha256"]))
    check_lookup_probe(probe, inputs)
    return pins, inputs, probe


def ranked_widening_report(*, integrated=True):
    """Reconcile the upgraded SDK and lookup session with the previous neutral dispatch."""
    development = ROOT.with_name("growth-15")
    root = ROOT.with_name("growth-16") if integrated else development
    prior = ROOT.with_name("growth-14")
    pins, inputs, probe = checked_ranked_upgrade(root, prior)
    if (probe["oldSourceEdit"] != "rejected" or probe["lockEdit"] != "rejected"
            or probe["newSourceEdit"] != ["src/Fulfillment.Application/Program.cs"]):
        raise ValueError("Unexpected SDK lookup freshness behavior")
    controls = read_json(development / "cast-check.json")
    original = ROOT.with_name("growth-13") / "ranked/cohesive-mcp"
    if controls["patch"] != sha(original / "submission.patch"):
        raise ValueError("Stock controls must use the original grouped query")
    expected_grade = read_json(original / "grade.json")
    expressions = ["0 : stock.Units", "0L : (long)stock.Units"]
    if controls["results"] != [dict(expression=expr, grade=expected_grade) for expr in expressions]:
        raise ValueError("Stock expressions did not reproduce the original ranked grade")
    report = single_mcp_report(root, prior, inputs, pins, ranked_related_report())
    report.update(inputsSha256=sha(root / "inputs.json"), castCheckSha256=sha(development / "cast-check.json"))
    if integrated:
        # Both sessions compare directly to #175. Keep the mismatched server run separately reproducible.
        if ranked_widening_report(integrated=False) != read_json(development / "report.json"):
            raise ValueError("Development session did not reproduce")
        check_catalog_update(development, root, inputs, pins, report["castCheckSha256"])
        check_frozen_query(root, pins)
        report.update(developmentReportSha256=sha(development / "report.json"),
                      semanticCheckSha256=sha(root / "semantic-check.json"))
    return report


def check_catalog_update(development, root, inputs, pins, cast_digest):
    """Require a server-only change and valid diagnostics for the same widened pick-list control."""
    before = read_json(development / "pins.json")
    server_keys = ("serverRevision", "serverPackage", "serverTreeSha256", "serverDll")
    if pins != before | {key: pins[key] for key in server_keys} or pins["serverDll"] == before["serverDll"]:
        raise ValueError("Only the packaged MCP server may change between widening sessions")
    if inputs != read_json(development / "inputs.json") | {"server": pins["serverDll"]}:
        raise ValueError("Changed SDK or checkpoint between widening sessions")
    probe = read_json(root / "semantic-check.json")
    old, new = probe["before"], probe["after"]
    if probe["controlSha256"] != cast_digest or old["id"] != new["id"] or old["id"] != "fulfillment/pick-list":
        raise ValueError("Mismatched semantic controls")
    if old["isValid"] or not any("widenInt64" in d["message"] for d in old["diagnostics"]["items"]):
        raise ValueError("Expected the earlier server to reject integer widening")
    if not new["domainValidationAvailable"] or not new["isValid"] or new["diagnostics"]["total"]:
        raise ValueError("The integrated server must validate the widened query")


def check_frozen_query(root, pins):
    """Tie an exported pick-list check to the submitted patch and host-only tool."""
    folder = root / "ranked/cohesive-mcp"
    frozen = read_json(folder / "semantic-validation.json")
    if (frozen["submissionSha256"] != sha(folder / "submission.patch")
            or frozen["serverSha256"] != pins["serverDll"]
            or frozen["result"]["id"] != "fulfillment/pick-list"):
        raise ValueError("Semantic validation did not use the frozen query and pinned server")


def check_projection_control(root, prior, pins):
    """Verify the unscored query on the old and new releases separately from author behavior."""
    packages = read_json(root / "package-check.json")
    required = {"Cohesive.dll", "Cohesive.Relations.dll", "Cohesive.Semantics.dll"}
    if (packages["revision"] != pins["serverRevision"]
            or packages["manifestSha256"] != pins["sdk"]["manifestSha256"]
            or not required.issubset(packages["sharedAssemblies"])):
        raise ValueError("Missing shared assembly checks for the pinned release")

    control = read_json(root / "control.json")
    original = prior / "ranked/cohesive-mcp"
    checked(original / "submission.patch", control["parentSubmissionSha256"])
    checked(root / "control.patch", control["deltaSha256"])
    if (control["before"]["kind"] != "setup-error"
            or "Only group keys" not in control["before"]["error"]
            or control["after"] != read_json(original / "grade.json")):
        raise ValueError("Unexpected grouped projection setup or ranked evidence")
    result = control["validation"]
    if (control["serverSha256"] != pins["serverDll"] or result["id"] != "fulfillment/pick-list"
            or not result["domainValidationAvailable"] or not result["isValid"] or result["diagnostics"]["total"]):
        raise ValueError("The bundled server must validate the grouped projection")


def ranked_projection_report():
    """Compare the joint release with #178 without requiring the author to use the new API."""
    root = ROOT.with_name("growth-17")
    prior = ROOT.with_name("growth-16")
    pins, inputs, probe = checked_ranked_upgrade(root, prior, joint_release=True)
    if (probe["oldSourceEdit"] != probe["newSourceEdit"]
            or probe["newSourceEdit"] != ["src/Fulfillment.Application/Program.cs"]
            or probe["lockEdit"] != "rejected"):
        raise ValueError("SDK lookup freshness changed between trials")
    check_projection_control(root, prior, pins)
    if (root / "ranked/cohesive-mcp/semantic-validation.json").is_file():
        check_frozen_query(root, pins)
    report = single_mcp_report(root, prior, inputs, pins, ranked_widening_report())
    return dict(inputsSha256=sha(root / "inputs.json"), controlSha256=sha(root / "control.json"),
                packageCheckSha256=sha(root / "package-check.json"), **report)


def single_mcp_report(root, prior, inputs, pins, before):
    """Check the prior report, fixed dispatch, actual guide exposure and independent grades."""
    arm = "cohesive-mcp"
    folder = root / "ranked" / arm
    checked(folder / "dispatch.json", pins["dispatchSha256"][arm])
    if before != read_json(prior / "report.json"):
        raise ValueError("Previous ranked report did not reproduce")
    previous, = (row for row in before["sessions"] if row["arm"] == arm)
    packet = checked(ROOT.with_name("growth-08") / "ranked-task.md", inputs["stages"]["ranked"]["packetSha256"])
    row = ranked_measurements(root, arm, inputs["stages"]["ranked"], packet, pins, previous["charged"])
    row["exclusions"] = grade_summary(folder / "exclusions.json")
    # An author can skip discovery. Only a successful targeted lookup must match the new example.
    for call in row["calls"]:
        if (call.get("topic") == pins["topic"] and call["status"] == "completed"
                and not call["receivedExample"]):
            raise ValueError("Unexpected external PostgreSQL example")
    return dict(pinsSha256=sha(root / "pins.json"), previousReportSha256=sha(prior / "report.json"),
                sessions=[row])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    trials = parser.add_mutually_exclusive_group()
    trials.add_argument("--integrated", action="store_true", help="Run both tasks using the integrated SDK")
    trials.add_argument("--repeat", action="store_true", help="Use the cancellation-only discovery trial")
    commands = parser.add_subparsers(dest="action", required=True)
    build = commands.add_parser("prepare")
    for name in ("source", "feed", "out"):
        build.add_argument(name, type=Path)
    ranked = commands.add_parser("prepare-ranked-sdk", help="Qualify the neutral task on the typed stock SDK")
    for name in ("source", "feed", "server_feed", "binary", "out"):
        ranked.add_argument(name, type=Path)
    commands.add_parser("report").add_argument("output", type=Path)
    for name in ("compact-report", "sdk-report", "ranked-sdk-report", "ranked-composite-report",
                 "ranked-sums-report", "ranked-index-report", "ranked-mappings-report",
                 "ranked-related-report", "ranked-widening-report", "ranked-widening-development-report",
                 "ranked-projection-report", *RANKED_REPORTS):
        commands.add_parser(name).add_argument("output", type=Path)
    args = parser.parse_args()
    trial = INTEGRATED if args.integrated else REPEAT if args.repeat else ORIGINAL
    if args.action == "prepare-ranked-sdk":
        prepare_ranked_sdk(args.source.resolve(), args.feed.resolve(), args.server_feed.resolve(),
                           args.binary.resolve(), args.out.resolve())
    elif args.action == "prepare":
        prepare(args.source.resolve(), args.feed.resolve(), args.out.resolve(), trial)
        verify_starts(args.out.resolve(), trial)
    elif args.action == "ranked-sdk-report":
        dump(args.output, ranked_sdk_report())
    elif args.action == "ranked-composite-report":
        dump(args.output, ranked_composite_report())
    elif args.action == "ranked-sums-report":
        dump(args.output, ranked_sums_report())
    elif args.action == "ranked-index-report":
        dump(args.output, ranked_index_report())
    elif args.action == "ranked-mappings-report":
        dump(args.output, ranked_mappings_report())
    elif args.action == "ranked-related-report":
        dump(args.output, ranked_related_report())
    elif args.action == "ranked-widening-development-report":
        dump(args.output, ranked_widening_report(integrated=False))
    elif args.action == "ranked-widening-report":
        dump(args.output, ranked_widening_report())
    elif args.action == "ranked-projection-report":
        dump(args.output, ranked_projection_report())
    elif args.action in RANKED_REPORTS:
        dump(args.output, ranked_lookup_report(*RANKED_REPORTS[args.action]))
    elif args.action in ("compact-report", "sdk-report"):
        dump(args.output, server_report(sdk_lookup=args.action == "sdk-report"))
    else:
        dump(args.output, report(trial))
