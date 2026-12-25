"""Prepare matched CLI-only and CLI plus MCP arms from one verified settlement application."""
import argparse
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import subprocess
import sys

from audit import DELIVERY, PAYMENT, REPEAT, ROOT, RUN, checkpoint, check_upgrade, grades, rebuild, validate_dispatch
from author_session import record, tool_digest
from cohesive_evals.evidence import dump, read_json, sha, trace_events
from discovery import GUIDE, check, render_guide, with_capabilities
from discovery_report import guide_reads
from grade_release import command, compiled_host
from participant import files
from transcripts import intervals
from warehouse_replay import apply
from sdk_release import checked, upgrade

sys.path.insert(0, str(ROOT / "mcp"))
from mounts import configure, extract_tool

PARENT = "cohesive-mcp"
ARMS = ("cohesive", PARENT)
PAIR = REPEAT.parent / "settlement-03"
INDEXED = PAIR.parent / "settlement-04"
RECEIPT = PAIR.parent / "settlement-05"
IDEMPOTENT = PAIR.parent / "settlement-06"
INTEGRATED = PAIR.parent / "settlement-07"
ATOMIC = PAIR.parent / "settlement-08"
OWNERSHIP = PAIR.parent / "settlement-09"
CONTEXT = PAIR.parent / "settlement-10"
AUTHORIZATION = PAIR.parent / "settlement-11"
BOUND = PAIR.parent / "settlement-12"
INTEGRATED_RELEASES = (INTEGRATED, OWNERSHIP)
DISCOVERY_ONLY = {ATOMIC: INTEGRATED, CONTEXT: OWNERSHIP}
WORKER = INDEXED / "sdk-delivery"
REPLAY = RECEIPT / "sdk-delivery"
CREATION = IDEMPOTENT / "transactional-creation"
ADMISSION = ATOMIC / "admission"
DENIED_BY_GRANT = {"read": ("capture", "refund"), "write": ("settlement",)}
RELEASE = PAIR / "tools.json"
# Each repeat starts from the preceding payment input before either author made edits.
RECEIPT_PARENTS = {
    RECEIPT: INDEXED, IDEMPOTENT: RECEIPT, INTEGRATED: IDEMPOTENT,
    OWNERSHIP: ATOMIC, AUTHORIZATION: CONTEXT, **DISCOVERY_ONLY,
}


def distribution(pair):
    """The authorization upgrade reuses both discovery tools and the application SDK from #260."""
    return CONTEXT if pair == AUTHORIZATION else pair


def repeat_release(pair):
    """Earlier repeats use the previous replay. A fresh release belongs to its own pair."""
    pair = distribution(pair)
    if pair in INTEGRATED_RELEASES:
        return pair / "release.json"
    if pair in DISCOVERY_ONLY:
        return DISCOVERY_ONLY[pair] / "release.json"
    return RECEIPT_PARENTS[pair] / "sdk-delivery/release.json"


def tool_pins(pair):
    """Validate the release policy before extracting tools or auditing an archived pair."""
    pair = distribution(pair)
    if pair in DISCOVERY_ONLY:
        tools = read_json(pair / "tools.json")
        original = tool_pins(DISCOVERY_ONLY[pair])
        if tools["lookupManifest"] != original["manifest"]:
            raise ValueError("Discovery must keep the original application lookup manifest")
        if any(tools[key] == original[key] for key in ("serverTree", "serverDll", "cliTree")):
            raise ValueError("Both discovery executables must change")
        return tools
    if pair not in INTEGRATED_RELEASES:
        return read_json(RELEASE)
    tools = read_json(pair / "tools.json")
    sdk = read_json(repeat_release(pair))
    if (tools["tag"], tools["manifest"]) != (sdk["tag"], sdk["manifestSha256"]):
        raise ValueError("Application and discovery tools must share the integrated SDK")
    if tools["cliTree"] != read_json(pair / "environment.json")["cliTree"]:
        raise ValueError("Integrated CLI must expose the application manifest")
    return tools


def prepare_tools(destination, feed, *, pair=PAIR):
    """Check both published tool packages and expose only the CLI to participant shells."""
    pair = distribution(pair)
    release = tool_pins(pair)
    manifest = checked(feed / "dependency-manifest.json", release["manifest"])
    checked(feed / "development-tools.sha256", release["checksums"])
    configure(destination, feed)
    cli = destination / "host-only/cli"
    extract_tool(feed, "Cohesive.Sdk.Cli", cli)
    if pair in DISCOVERY_ONLY:
        # Only change the discovery binaries. Resolve API signatures against the old SDK.
        manifest = checked(DISCOVERY_ONLY[pair] / "sdk.json", release["lookupManifest"])
    elif pair not in INTEGRATED_RELEASES:
        # Earlier releases froze the CLI tree with its original lookup manifest.
        manifest = checked(REPEAT / "sdk.json", read_json(DELIVERY)["manifestSha256"])
    shutil.copyfile(manifest, cli / "dependency-manifest.json")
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
    cli = prepare_tools(destination, feed)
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
    stage_pair(source, guide, cli, destination, pair)
    print(check(source, previous["authorImage"], pair / GUIDE.name))


def stage_pair(source, guide, cli, destination, pair):
    """Fork identical workspaces, preserve the parent stores and verify any archived pins."""
    seed = checkpoint(PARENT)
    server = cli.parent / "server"
    digest = tool_digest(cli)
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


def reconstruct(parents, packages, delivery, tools, destination, *, pair=PAIR):
    """Rebuild both submissions from their common payment parent without starting a new author."""
    starter = destination / "starter"
    rebuild(PARENT, parents, packages, starter, submitted=False, delivery_feed=delivery)
    prepare(starter / PARENT, destination, tools, pair=pair)
    apply_pair(destination, pair)


def apply_pair(destination, pair):
    """Require the dispatched inputs before applying submission and control patches."""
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
        if pair == RECEIPT:
            check_receipt_registration(application, arm, expected_arm=arm)
    if pair == INDEXED:
        check_registration(destination / "submitted" / PARENT)


def check_registration(work, probe=INDEXED / "compatibility", expected=INDEXED / "compatibility/output.txt", *,
                       defines=""):
    """Check the frozen receipt transitions in a disposable container without changing the submission."""
    image = read_json(INDEXED / PARENT / "dispatch.json")["authorImage"]
    project = "tests/Fulfillment.Tests"
    with compiled_host(work, image=image) as (host, build):
        build.check_returncode()
        # The application stays unchanged. Only the isolated test entry point is replaced.
        command(host, "sh", "-ec", 'printf "%s" "$1" > tests/Fulfillment.Tests/Program.cs',
                "sh", defines + (probe / "Program.cs").read_text())
        command(host, "dotnet", "restore", project, "--locked-mode")
        result = command(host, "dotnet", "run", "--project", project, "--no-restore")
        if result.stdout != expected.read_text():
            raise ValueError(f"Receipt registration evidence changed: {result.stdout}")


def receipt_starter(source, feed, tools, destination, *, pair=RECEIPT):
    """Repin the indexed payment starter and both lookup manifests without changing the guide."""
    parent = RECEIPT_PARENTS[pair]
    prior = read_json(parent / PARENT / "dispatch.json")
    if files(source) != prior["source"]:
        raise ValueError("Expected the preceding payment starter before settlement")
    pin = read_json(repeat_release(pair))
    manifest = checked(feed / "dependency-manifest.json", pin["manifestSha256"])
    cli = prepare_tools(destination, tools, pair=pair)
    changes_sdk = distribution(pair) not in DISCOVERY_ONLY
    if changes_sdk and pair not in INTEGRATED_RELEASES:
        shutil.copyfile(manifest, cli / manifest.name)
    work = shutil.copytree(source, destination / "starter")
    if pair == AUTHORIZATION:
        apply(work, authorization_patch())
        receipt_source(prior["source"], files(work), pair=pair)
    elif changes_sdk:
        upgrade(work, feed, pin["previous"], pin["manifestSha256"], include_tests=True)

    # The author sees the exact old guide. Check its example against the installed references
    # using a separate file outside either participant's mount.
    example = destination / "guide-check.md"
    guide_version = read_json(WORKER / "release.json")["previous"]
    example.write_text((work / GUIDE.name).read_text().replace(guide_version, pin["sourceRevision"][:8]))
    print(check(work, prior["authorImage"], example))

    if changes_sdk and tool_digest(cli) != read_json(pair / "environment.json")["cliTree"]:
        raise ValueError("Unexpected CLI or lookup manifest")
    stage_pair(work, (INDEXED / GUIDE.name).read_text(), cli, destination, pair)


def check_authorization_upgrade(work):
    """Migrate the actual settlement input twice and retry both retained payment decisions across restart."""
    from contextlib import ExitStack
    from author_database import POSTGRES_ENV, carried_database
    from grade_release import DLL
    from reservation_partner import vendor, ledger
    from verify_settlement import equal, post, retained, serve
    from warehouse_search import warehouse_search

    seed = checkpoint(PARENT)
    archive = RUN / PARENT / "input"
    payments = read_json(archive / "payment-ledger.json")
    reservations = read_json(archive / "provider-ledger.json")
    with compiled_host(work, environment=POSTGRES_ENV, image=seed["authorImage"]) as (host, build), ExitStack() as stack:
        build.check_returncode()
        stack.enter_context(carried_database(host, archive / "database.dump", seed["databaseSha256"]))
        stack.enter_context(warehouse_search(host, archive=archive / "search.tar.gz", digest=seed["searchSha256"]))
        inventory = stack.enter_context(vendor(host, initial=archive / "provider-ledger.json"))
        processor = stack.enter_context(vendor(host, initial=archive / "payment-ledger.json", payment=True))
        for _ in range(2):
            command(host, "dotnet", DLL, "--migrate-only")
            with serve(host):
                retained(host, payments, reservations)
                for _, order, amount, *_ in payments:
                    route = f"/orders/{order}/payment-authorization"
                    equal("retained-replay", 202, post(host, route, {"amountMinor": amount})[0])
                    equal("retained-conflict", 409, post(host, route, {"amountMinor": amount + 1})[0])
                retained(host, payments, reservations)
                equal("unchanged-payments", payments, ledger(processor, payment=True))
                equal("unchanged-reservations", reservations, ledger(inventory))
    return dict(kind="passed", migrations=2, approvals=1, declines=1, replays=4, conflicts=4)


def audit_authorization(starter):
    """Require the original payment outcomes plus both replay and conflict checks on each migration."""
    for name in ("grade", "decline-fault", "wire"):
        expected = read_json(PAYMENT / PARENT / "session" / f"{name}.json")
        if read_json(starter / f"{name}.json") != expected:
            raise ValueError(f"Changed payment checkpoint outcome for {name}")
    if read_json(starter / "upgrade.json") != dict(
        kind="passed", migrations=2, approvals=1, declines=1, replays=4, conflicts=4
    ):
        raise ValueError("Incomplete payment checkpoint upgrade")


def authorization_patch():
    """Verify the pre-session patch that upgrades the payment application on the prior SDK."""
    starter = AUTHORIZATION / "starter"
    return checked(starter / "authorization.patch", read_json(starter / "delta.json")["patch"])


def bound_authorization(source, feed, destination):
    """Rebuild the payment-only checkpoint from #264. Reject a submission or any unpinned change."""
    prior = read_json(AUTHORIZATION / PARENT / "dispatch.json")
    if files(source) != prior["source"]:
        raise ValueError("Expected the unedited settlement-11 payment starter")
    pin = read_json(BOUND / "release.json")
    manifest = checked(feed / "dependency-manifest.json", pin["manifestSha256"])
    if read_json(manifest)["sourceRevision"] != pin["sourceRevision"]:
        raise ValueError("Unexpected payment SDK revision")
    starter = BOUND / "starter"
    delta = read_json(starter / "delta.json")
    patch = checked(starter / "authorization.patch", delta["patch"])
    work = shutil.copytree(source, destination / "work")
    # The patch adds the delivery adapter at the old version. Relock both projects once, offline.
    apply(work, patch)
    upgrade(work, feed, pin["previous"], pin["manifestSha256"], include_tests=True)
    if tool_digest(work) != delta["tree"]:
        raise ValueError("Bound payment starter does not match the pinned application, guide and dependencies")
    return work


def qualify_authorization(source, work, destination):
    """Check clean starts, already resolved orders and replacement during either lost reply."""
    reports = destination / "reports"
    reports.mkdir()
    driver = Path(__file__).resolve().parents[1] / "driver" / "warehouse_grade.py"

    def run(application, name, *options, after=None):
        """Use a fresh restore per schedule and preserve setup failures separately from oracle failures."""
        output = reports / (f"upgrade-{after}.json" if after else f"{name}.json")
        subprocess.run([
            sys.executable, str(driver), "payment", str(application), str(PAYMENT / PARENT / "input"),
            str(output), "--migration-arg=--migrate-only", *options,
        ], check=True)
        result = read_json(output)
        if result.get("kind") in ("setup", "unsupported", "build"):
            raise RuntimeError(f"Cannot run payment {output.stem}: {result}")
        expected = read_json(PAYMENT / PARENT / "session" / f"{name}.json")
        if after:
            expected["replacementAfter"] = after
        if result != expected:
            raise ValueError(f"Payment {output.stem} differs from the frozen oracle: {result}")

    run(work, "grade")
    run(work, "decline-fault", "--decline-fault")
    run(work, "wire", "--fuzz")
    dump(reports / "upgrade.json", check_authorization_upgrade(work))
    audit_authorization(reports)
    # Build the predecessor and replacement separately in the same isolated host.
    with TemporaryDirectory(dir=destination) as folder:
        old = shutil.copytree(source, Path(folder) / "prior")
        shutil.copytree(work, old / "replacement")
        run(old, "grade", "--payment-upgrade", after="approval")
        run(old, "decline-fault", "--payment-upgrade", "--decline-fault", after="decline")


def receipt_source(source, updated, *, pair=RECEIPT):
    """Check every dependency hash and reject changes to the historical guide or application."""
    if pair == AUTHORIZATION:
        starter = authorization_patch().parent
        expected = dict(source)
        for path, digest in read_json(starter / "delta.json")["files"].items():
            if Path(path).parent != Path("src/Fulfillment.Application") or not path.endswith(".cs"):
                raise ValueError("Unexpected SDK, dependency or guide change")
            if digest is None:
                del expected[path]
            else:
                expected[path] = digest
        if updated != expected:
            raise ValueError("Unexpected SDK or application change outside the pinned payment upgrade")
        return
    if pair in DISCOVERY_ONLY:
        if source != updated:
            raise ValueError("Unexpected SDK or inherited source change in the discovery-only repeat")
        return
    release = repeat_release(pair)
    check_upgrade(PARENT, source, updated, previous=read_json(release)["previous"],
                  release_path=release, manifest_path=pair / "sdk.json")


def upgrade_submission(submission, feed, destination, pin, trees):
    """Reject a different frozen tree, SDK manifest or restored dependency closure."""
    if tool_digest(submission) != trees["submitted"]:
        raise ValueError("Expected the frozen submission before any SDK changes")
    manifest = checked(feed / "dependency-manifest.json", pin["manifestSha256"])
    if read_json(manifest)["sourceRevision"] != pin["sourceRevision"]:
        raise ValueError("Unexpected SDK revision for the replay")
    destination.mkdir(parents=True)
    upgraded = shutil.copytree(submission, destination / "pin-only")
    upgrade(upgraded, feed, pin["previous"], pin["manifestSha256"], include_tests=True)
    if tool_digest(upgraded) != trees["pin-only"]:
        raise ValueError("Unexpected package or lock changes in the SDK-only copy")
    return upgraded


def build_delivery(submission, feed, destination):
    """Reproduce the registration, worker and wrong-source variants from the frozen MCP tree."""
    pin = read_json(WORKER / "release.json")
    trees = pin["trees"]
    upgraded = upgrade_submission(submission, feed, destination, pin, trees)
    # Keep the historical negative probe intact for the SDK used during authoring.
    probe = shutil.copytree(INDEXED / "compatibility", destination / "probe")
    apply(probe, WORKER / "probe.patch")
    check_registration(upgraded, probe, WORKER / "registration.txt")
    current = upgraded
    for name in ("delivery", "wrong-source"):
        current = shutil.copytree(current, destination / name)
        apply(current, WORKER / f"{name}.patch")
        if tool_digest(current) != trees[name]:
            raise ValueError(f"Unexpected source after {name}")


def require_wrong_source(result, calls):
    """Distinguish a rejected receipt from an idle worker, a wrong key or an infrastructure failure."""
    if result.get("kind") != "behavioral" or result.get("assertion") != "refund-restored":
        raise ValueError("Expected the refund-restored control failure")
    status, row = result["observed"]
    if (status != 200 or row["state"] != "RefundPending" or not row["captureReference"]
            or row["refundReference"] is not None):
        raise ValueError("A receipt for another capture must leave the refund pending")
    state = calls.get("delivery", {})
    if (not all(state.get(field) is True for field in ("Parked", "Eligible", "HasPinnedKey", "KeyMatches"))
            or state.get("Attempts", 0) < 1):
        raise ValueError("Expected a parked row with the original pinned key")
    check_movements(calls, 1, 1, "refund")


def check_movements(calls, captures, refunds, upgrade=None):
    """Require exact provider commits and POST attempts, plus a fresh lookup for a lost reply."""
    total = calls["total"]
    if (calls["committed"] != captures + refunds or total["POST captures"] != captures
            or total["POST refunds"] != refunds):
        raise ValueError("Unexpected POST or ledger count")
    if upgrade:
        before = calls["beforeUpgrade"]
        lookup = f"GET {upgrade}s"
        if (before["POST captures"] != 1 or before["POST refunds"] != int(upgrade == "refund")
                or total[lookup] <= before[lookup]):
            raise ValueError(f"Missing recovery by lookup after {upgrade}")


def check_retained(results, baseline):
    """Verify that the replay preserved the same offline, payment and submission checks."""
    for name in ("retained-offline.json", "retained-payment.json", "submitted-tests.json"):
        if read_json(results / name) != read_json(baseline / name):
            raise ValueError(f"Retained evidence changed for {results.name}/{name}")


def check_recovery(results, baseline):
    """Compare the replay with qualified grades and independently check both replacement boundaries."""
    for name in ("grade", "pending", "wire", "upgrade-capture", "upgrade-refund"):
        after = name.removeprefix("upgrade-") if name.startswith("upgrade-") else None
        previous = "pending" if after else name
        expected = read_json(baseline / f"{previous}.json")
        if after:
            expected["upgradeAfter"] = after
        if expected["kind"] != "passed" or read_json(results / f"{name}.json") != expected:
            raise ValueError(f"Unexpected SDK delivery result for {name}")
        check_movements(read_json(results / f"{name}.attempts.json"),
                        expected["captures"], expected["refunds"], after)


def check_delivery(results):
    """Verify the original projected-receipt replay, including its wrong-source control."""
    check_recovery(results, INDEXED / PARENT)
    require_wrong_source(read_json(results / "wrong-source.json"),
                         read_json(results / "wrong-source.attempts.json"))


def grade_recovery(submission, destination):
    """Use the common MCP payment parent for every replay and return its fresh results directory."""
    from refund_replay import grade
    from warehouse_grade import SettlementMode, main as run_grade

    worker = destination / "delivery"
    results = destination / "results"
    results.mkdir()
    grade(worker, results / "grade.json", SettlementMode.STANDARD)
    grade(worker, results / "pending.json", SettlementMode.PENDING)
    case = RUN / PARENT
    run_grade(["settlement", str(worker), str(case / "input"), str(results / "wire.json"),
               *read_json(case / "session/migration-args.json"), "--fuzz"])
    for mode in (SettlementMode.CAPTURE, SettlementMode.REFUND):
        work = shutil.copytree(submission, destination / "upgrades" / mode.value)
        shutil.copytree(worker, work / "replacement")
        grade(work, results / f"{mode.value}.json", mode)
    return results


def qualify_delivery(submission, destination):
    """Run the original worker checks and verify parking on a projected receipt with a bad source."""
    from refund_replay import grade, inspect_delivery
    from warehouse_grade import SettlementMode

    results = grade_recovery(submission, destination)
    work = shutil.copytree(submission, destination / "upgrades/wrong-source")
    shutil.copytree(destination / "wrong-source", work / "replacement")
    grade(work, results / "wrong-source.json", SettlementMode.REFUND, observer=inspect_delivery)
    check_delivery(results)


def build_receipt_replay(arm, submission, feed, destination, *, artifacts=REPLAY):
    """Upgrade one frozen arm and reject changes outside its pinned replay and control."""
    pin = read_json(artifacts / "release.json")
    trees = pin["trees"][arm]
    upgraded = upgrade_submission(submission, feed, destination, pin, trees)
    worker = shutil.copytree(upgraded, destination / "delivery")
    if artifacts == REPLAY:
        # Only the earlier trial replaces a handwritten worker after probing both models.
        check_receipt_registration(upgraded, arm, expected_arm="cohesive")
        apply(worker, artifacts / "shared.patch")
    apply(worker, artifacts / f"{arm}.patch")
    control = shutil.copytree(worker, destination / "without-refund")
    apply(control, artifacts / "without-refund.patch")
    if tool_digest(worker) != trees["delivery"] or tool_digest(control) != trees["control"]:
        raise ValueError("Unexpected worker or control patch")


def check_receipt_registration(work, arm, *, expected_arm):
    """Run the same post-session probe with each submission’s original entity owner."""
    probe = RECEIPT / "compatibility"
    defines = "#define MCP_DOMAIN\n" if arm == PARENT else ""
    check_registration(work, probe, probe / f"{expected_arm}.txt", defines=defines)


def check_receipt_replay(arm, results, *, baseline=RECEIPT):
    """Require all outcomes and distinguish a disconnected refund route from a setup failure."""
    check_recovery(results, baseline / arm)
    check_control(read_json(results / "without-refund.json"), read_json(results / "without-refund.attempts.json"))


def qualify_receipt_replay(arm, submission, destination, *, baseline=RECEIPT):
    """Exercise the SDK worker, two replacements and a copy with only refund delivery disabled."""
    from refund_replay import grade
    from warehouse_grade import SettlementMode

    results = grade_recovery(submission, destination)
    grade(destination / "without-refund", results / "without-refund.json", SettlementMode.PENDING)
    check_receipt_replay(arm, results, baseline=baseline)


def restricted_identity(source, destination, grant):
    """Give a copy of the demo host one grant. Refuse an unexpected identity fixture."""
    demo = Path("src/Fulfillment.Application/FulfillmentDemoIdentity.cs")
    text = (source / demo).read_text()
    grants = '["fulfillment.write", "fulfillment.read"]'
    if text.count(grants) != 1 or grant not in ("read", "write"):
        raise ValueError("Expected the two-grant settlement fixture and one known capability")
    shutil.copytree(source, destination)
    (destination / demo).write_text(text.replace(grants, f'["fulfillment.{grant}"]'))


def qualify_grants(destination):
    """Restore each restricted host independently and check denials before disclosing order existence."""
    from author_database import POSTGRES_ENV, carried_database
    from grade_release import DLL, serve
    from verify_settlement import app, equal
    from warehouse_search import warehouse_search

    archive = RUN / PARENT / "input"
    seed = read_json(archive / "checkpoint.json")
    approved = read_json(archive / "payment-ledger.json")[0][1]
    for grant, denied in DENIED_BY_GRANT.items():
        work = destination / f"{grant}-only"
        restricted_identity(destination / "delivery", work, grant)
        observed = {}
        with compiled_host(work, environment=POSTGRES_ENV, image=seed["authorImage"]) as (host, build):
            if build.returncode:
                raise RuntimeError(f"{grant}-only host failed to build: {build.stdout}{build.stderr}")
            with (carried_database(host, archive / "database.dump", seed["databaseSha256"]),
                  warehouse_search(host, archive=archive / "search.tar.gz", digest=seed["searchSha256"])):
                command(host, "dotnet", DLL, "--migrate-only")
                with serve(host):
                    for case, subject in (("authorized", approved), ("unknown", "missing")):
                        for action in denied:
                            method = "GET" if action == "settlement" else "POST"
                            reply = app(host, f"/orders/{subject}/{action}", method)
                            equal(f"{grant}-only-{case}-{action}", (403, None), reply)
                            observed[f"{case}/{action}"] = reply[0]
        dump(destination / "results" / f"{grant}-only.json", observed)


def check_admission(results):
    """Check recovery and access decisions independently of the participant's recorded grades."""
    check_recovery(results, ATOMIC / PARENT)
    for grant, denied in DENIED_BY_GRANT.items():
        expected = {f"{case}/{action}": 403 for case in ("authorized", "unknown") for action in denied}
        if read_json(results / f"{grant}-only.json") != expected:
            raise ValueError(f"Unexpected decisions for {grant}-only identity")
    check_ownership_denial(read_json(results / "mixed-fields.json"), read_json(results / "mixed-fields.attempts.json"))


def check_ownership_denial(control, calls):
    """Only credit an early 403 with a complete, empty processor history."""
    if control != dict(kind="behavioral", assertion="refund-before-capture", expected=409, observed=403):
        raise ValueError("Expected an ownership denial on the mixed-field control")
    expected = {f"{method} {route}": 0 for method in ("GET", "POST") for route in ("captures", "refunds")}
    if calls["committed"] != 0 or calls["total"] != expected:
        raise ValueError("Unexpected processor traffic before the ownership denial")


def replay_admission(submission, destination, *, qualify):
    """Patch copies of the frozen settlement-08 MCP host on its existing SDK and optionally grade them."""
    from refund_replay import grade
    from warehouse_grade import SettlementMode

    trees = read_json(ADMISSION / "trees.json")
    if tool_digest(submission) != trees["submission"]:
        raise ValueError("Expected the frozen settlement-08 MCP application")
    worker = shutil.copytree(submission, destination / "delivery")
    apply(worker, ADMISSION / "cohesive-mcp.patch")
    control = shutil.copytree(worker, destination / "control")
    apply(control, ADMISSION / "mixed-fields.patch")
    if tool_digest(worker) != trees["delivery"] or tool_digest(control) != trees["control"]:
        raise ValueError("Unexpected admission replay or mixed-field control")
    if qualify:
        results = grade_recovery(submission, destination)
        qualify_grants(destination)
        grade(control, results / "mixed-fields.json", SettlementMode.PENDING)
        check_admission(results)


def check_ownership_replay(results):
    """Require the #256 control to fail for the misnamed owner and its aligned sibling to retain recovery."""
    rejected = read_json(results / "rejected.json")
    required = ("services.binding.ownershipFieldInvalid", "'capture'", "'example/order'", "'Partition'")
    if rejected["exitCode"] in (0, 124) or not all(part in rejected["diagnostic"] for part in required):
        raise ValueError("Expected a binding failure naming the operation, resource and missing owner")
    if read_json(results / "aligned.json") != read_json(ADMISSION / "results/pending.json"):
        raise ValueError("Aligned host changed the qualified pending recovery outcome")
    check_movements(read_json(results / "aligned.attempts.json"), 1, 1)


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
    if pair == AUTHORIZATION:
        audit_authorization(pair / "starter")
    hashes = tool_pins(pair)
    source = dict(parent["source"])
    previous = RECEIPT_PARENTS.get(pair)
    guide_pair = INDEXED if previous else pair
    source[GUIDE.name] = sha(guide_pair / GUIDE.name)
    if previous:
        source = read_json(pair / PARENT / "dispatch.json")["source"]
        if distribution(pair) not in DISCOVERY_ONLY:
            hashes["cliTree"] = read_json(pair / "environment.json")["cliTree"]
    excerpt = None
    if guide_pair == INDEXED:
        excerpt = index_excerpt((guide_pair / GUIDE.name).read_text(), (PAIR / GUIDE.name).read_text())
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
            if previous:
                baseline = read_json(previous / arm / "dispatch.json")
                receipt_source(baseline["source"], source, pair=pair)
                baseline.update(source=source, discoveryCliSha256=hashes["cliTree"])
            else:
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
    bound = commands.add_parser("bound-authorization", help="Rebuild the SDK-bound payment checkpoint")
    bound.add_argument("starter", type=Path)
    bound.add_argument("feed", type=Path)
    bound.add_argument("destination", type=Path)
    bound.add_argument("--qualify", action="store_true", help="Check payment recovery, upgrades and wire behavior")
    prior = commands.add_parser("check-authorization", help="Replay the retained approvals and declines")
    prior.add_argument("work", type=Path)
    prior.add_argument("report", type=Path)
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
    worker = commands.add_parser("delivery", help="Rebuild the indexed MCP submission with SDK delivery")
    worker.add_argument("--qualify", action="store_true", help="Run fresh processor and recovery checks")
    worker.add_argument("submission", type=Path)
    worker.add_argument("feed", type=Path)
    worker.add_argument("destination", type=Path)
    audit = commands.add_parser("audit")
    audit.add_argument("report", type=Path)
    receipt = commands.add_parser("receipt", help="Repeat discovery on the receipt guard SDK")
    receipt.add_argument("starter", type=Path, help="Preceding payment input before author edits")
    receipt.add_argument("feed", type=Path)
    receipt.add_argument("tools", type=Path)
    receipt.add_argument("destination", type=Path)
    receipt.add_argument("--rebuild", action="store_true", help="Also apply both submissions and controls")
    trial = audit.add_mutually_exclusive_group()
    trial.add_argument("--receipt", dest="pair", action="store_const", const=RECEIPT, help="Receipt guard SDK")
    for choice in (trial, receipt.add_mutually_exclusive_group()):
        choice.add_argument("--idempotent", dest="pair", action="store_const", const=IDEMPOTENT,
                            help="Idempotent receipt SDK")
        choice.add_argument("--authorization", dest="pair", action="store_const", const=AUTHORIZATION,
                            help="Modernized payment authorization starter on the settlement-10 SDK and tools")
        choice.add_argument("--context", dest="pair", action="store_const", const=CONTEXT,
                            help="Service composition guidance with the settlement-09 SDK")
        choice.add_argument("--ownership", dest="pair", action="store_const", const=OWNERSHIP,
                            help="Integrated ownership validation and incremental service registration")
        choice.add_argument("--atomic", dest="pair", action="store_const", const=ATOMIC,
                            help="Original integrated application with the atomic-service discovery tools")
        choice.add_argument("--integrated", dest="pair", action="store_const", const=INTEGRATED,
                            help="Integrated settlement SDK and matching discovery tools")
    admission = commands.add_parser("admission", help="Replay atomic binding on the existing settlement-08 host")
    admission.add_argument("submission", type=Path)
    admission.add_argument("destination", type=Path)
    admission.add_argument("--qualify", action="store_true", help="Run recovery, grants and ownership checks")
    replay_sdk = commands.add_parser("replay", help="Verify SDK delivery on a frozen receipt trial")
    replay_sdk.add_argument("arm", choices=ARMS)
    replay_sdk.add_argument("submission", type=Path)
    replay_sdk.add_argument("feed", type=Path)
    replay_sdk.add_argument("destination", type=Path)
    replay_sdk.add_argument("--creation", action="store_true", help="Replay atomic admission on the settlement-06 MCP arm")
    replay_sdk.add_argument("--qualify", action="store_true", help="Run fresh worker checks")
    args = parser.parse_args()
    selected = INDEXED if args.indexed else PAIR
    if args.action == "bound-authorization":
        work = bound_authorization(args.starter, args.feed, args.destination.resolve())
        if args.qualify:
            qualify_authorization(args.starter, work, args.destination.resolve())
    elif args.action == "check-authorization":
        receipt_source(read_json(CONTEXT / PARENT / "dispatch.json")["source"], files(args.work), pair=AUTHORIZATION)
        dump(args.report, check_authorization_upgrade(args.work))
    elif args.action == "prepare":
        prepare(args.starter.resolve(), args.destination.resolve(), args.tools.resolve(), pair=selected)
    elif args.action == "receipt":
        pair = args.pair or RECEIPT
        receipt_starter(args.starter, args.feed, args.tools, args.destination.resolve(), pair=pair)
        if args.rebuild:
            apply_pair(args.destination.resolve(), pair)
    elif args.action == "admission":
        replay_admission(args.submission.resolve(), args.destination.resolve(), qualify=args.qualify)
    elif args.action == "replay":
        if args.creation and args.arm != PARENT:
            parser.error("The atomic creation replay requires the settlement-06 MCP submission")
        target = CREATION if args.creation else REPLAY
        build_receipt_replay(args.arm, args.submission.resolve(), args.feed, args.destination.resolve(), artifacts=target)
        if args.qualify:
            qualify_receipt_replay(args.arm, args.submission.resolve(), args.destination.resolve(), baseline=target.parent)
            if args.creation:
                qualify_grants(args.destination.resolve())
    elif args.action == "delivery":
        build_delivery(args.submission.resolve(), args.feed.resolve(), args.destination.resolve())
        if args.qualify:
            qualify_delivery(args.submission.resolve(), args.destination.resolve())
    elif args.action == "rebuild":
        reconstruct(args.parents, args.packages, args.delivery, args.tools, args.destination.resolve(), pair=selected)
    else:
        if args.pair and args.indexed:
            parser.error("Choose one archived pair")
        selected = args.pair or selected
        report = audit_pair(pair=selected)
        if args.indexed:
            results = WORKER / "results"
            check_delivery(results)
            check_retained(results, INDEXED / PARENT)
        if selected == RECEIPT:
            for arm in ARMS:
                check_receipt_replay(arm, REPLAY / arm)
                check_retained(REPLAY / arm, RECEIPT / arm)
        if selected == IDEMPOTENT:
            # Separate post-session check. No retroactive changes to either author's grade.
            check_receipt_replay(PARENT, CREATION / "results", baseline=IDEMPOTENT)
            prior = IDEMPOTENT / "prior-sdk"
            pending = read_json(prior / "pending.json")
            if pending["kind"] != "passed" or pending != read_json(IDEMPOTENT / PARENT / "pending.json"):
                raise ValueError("Prior SDK did not reproduce the pending refund scenario")
            check_movements(read_json(prior / "pending.attempts.json"), 1, 1)
        if selected == OWNERSHIP:
            check_ownership_replay(OWNERSHIP / "binding")
        if selected == ATOMIC:
            check_admission(ADMISSION / "results")
            check_retained(ADMISSION / "results", ATOMIC / PARENT)
        dump(args.report, report)
