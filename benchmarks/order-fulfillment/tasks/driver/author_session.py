"""Run a fresh bounded development turn on one qualified arm and retain its working tree and database."""
import argparse
from contextlib import ExitStack, contextmanager
import asyncio
import hashlib
import gzip
import json
import re
from pathlib import Path
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
# Frozen discovery and registration drivers import the session observer here.
from cohesive_evals.harness.codex import observe as observe
from cohesive_evals.harness import check_timing
from cohesive_evals.harness.codex import MODEL, SECONDS, controller, run as run_codex
from author_database import CONNECTION, POSTGRES_ENV, carried_database, seed_for
from cohesive_evals.harness.budget import CALIBRATION, GROWTH, ORIGINAL
from participant import SDK, files
from sdk_release import checked
from refresh import refresh, server_manifest
from warehouse_search import warehouse_search
from reservation_partner import vendor
from forecast_service import predictor
from warehouse_broker import warehouse_broker, records
from warehouse_cosmos import warehouse_cosmos, write

HERE = Path(__file__).resolve().parent



def output_policy():
    """Identify the pinned shell filter independently of participant source files."""
    path = HERE / "bounded_output.sh"
    return dict(limitBytes=6000, filterSha256=hashlib.sha256(path.read_bytes()).hexdigest())


def output_mounts(output, image, claude):
    """Install an author-only output filter, retaining the image's original shell for execution."""
    script = HERE / "bounded_output.sh"
    if claude:
        return ["-v", f"{script}:/tools/bounded-output:ro"]
    # On the pinned Ubuntu SDK /bin/sh links to dash. Avoid replacing its shell semantics.
    original = output / "original-sh"
    with original.open("xb") as stream:
        subprocess.run(["docker", "run", "--rm", "--network", "none", image, "cat", "/bin/dash"],
                       stdout=stream, check=True)
    original.chmod(0o755)
    return ["-v", f"{original}:/tools/original-sh:ro", "-v", f"{script}:/usr/bin/dash:ro"]


def record(path, value):
    """Write structured evaluator evidence outside the participant's writable filesystem."""
    path.write_text(json.dumps(value, indent=2) + "\n")


def check_windows(container, trace):
    """Retain measured test exits separately from controller status, even when a shell masks a failure."""
    try:
        samples = check_timing.parse(check_timing.collect(container))
        commands = []
        with trace.open() as stream:
            for line in stream:
                event = json.loads(line)
                if event.get("method") == "item/completed":
                    item = event["params"]["item"]
                    if item["type"] == "commandExecution":
                        commands.append({key: item.get(key) for key in ("startedAtMs", "completedAtMs", "command")})
        return dict(kind="observed", invocations=check_timing.correlate(samples, commands))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as error:
        # A missing diagnostic cannot replace the actual model stop or its sealed source.
        return dict(kind="unavailable", error=type(error).__name__)


async def refresh_requests(work, template, published, requests):
    """Honor explicit participant refreshes and return success or a diagnostic on the private control mount."""
    while True:
        await asyncio.sleep(0.25)
        marker = requests / "request"
        if marker.is_symlink() or not marker.is_file():
            continue
        try:
            await asyncio.to_thread(refresh, work, template, published)
            message = "Ready"
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            message = f"Refresh failed: {type(error).__name__}. Build the application and check the transition declarations."
        # Remove an existing participant-created link before creating a fresh status file.
        result = requests / "result"
        result.unlink(missing_ok=True)
        with result.open("x") as stream:
            stream.write(message + "\n")
        # Acknowledge only after the complete result replaces any previous response.
        marker.unlink(missing_ok=True)


@contextmanager
def temporal_service(container, image):
    """Provide a fresh local scheduler on disconnected loopback for one complete case."""
    if not image:
        yield
        return
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise ValueError("Use a pinned Temporal image ID")
    name = subprocess.check_output([
        "docker", "run", "--rm", "-d", "--network", f"container:{container}", image,
        "temporal", "server", "start-dev", "--headless", "--ip", "127.0.0.1",
    ], text=True).strip()
    try:
        for _ in range(30):
            health = subprocess.run(["docker", "exec", name, "temporal", "operator", "cluster", "health"],
                                    capture_output=True, timeout=10)
            if not health.returncode:
                break
            time.sleep(.25)
        else:
            raise RuntimeError("Temporal health check failed")
        yield name
    finally:
        subprocess.run(["docker", "stop", "-t", "1", name], check=True, stdout=subprocess.DEVNULL)


@contextmanager
def session_services(container, archive, digest, output, checkpoint, *, search=False,
                     partner=False, expiry=False, payment=False, forecast=False, cosmos_tool=None):
    """Restore the selected fixtures before dispatch and unwind them if any startup step fails."""
    previous = archive.parent
    ledger = None
    if checkpoint.get("providerSha256"):
        ledger = previous / "provider-ledger.json"
        if hashlib.sha256(ledger.read_bytes()).hexdigest() != checkpoint["providerSha256"]:
            raise ValueError("Inherited provider ledger digest mismatch")
    history = None
    if checkpoint.get("brokerSha256"):
        topic = (previous / "broker.json").read_bytes()
        if hashlib.sha256(topic).hexdigest() != checkpoint["brokerSha256"]:
            raise ValueError("Inherited topic archive digest mismatch")
        history = json.loads(topic)
    if checkpoint.get("cosmosSha256") and cosmos_tool is None:
        raise ValueError("A Cosmos source checkpoint requires its admitted fixture tool")

    with ExitStack() as stack:
        stack.enter_context(carried_database(
            container, archive, digest, output / "database.dump",
            logical=bool(checkpoint.get("logicalReplication")),
            vacuum_analyze=checkpoint.get("databasePreparation") == "vacuum-analyze",
        ))
        if search:
            search_digest = checkpoint.get("searchSha256")
            stack.enter_context(warehouse_search(
                container, archive=previous / "search.tar.gz" if search_digest else None,
                digest=search_digest, final_dump=output / "search.tar.gz",
            ))
        if partner:
            stack.enter_context(vendor(container, output / "provider-ledger.json", initial=ledger, expiry=expiry))
        if payment:
            prior = None
            if checkpoint.get("paymentSha256"):
                prior = checked(previous / "payment-ledger.json", checkpoint["paymentSha256"])
            stack.enter_context(vendor(container, output / "payment-ledger.json", payment=True,
                                       initial=prior, settlement=prior is not None))
        if forecast:
            stack.enter_context(predictor(container, output / "forecast-ledger.json"))
        if checkpoint.get("productPlanner"):
            sys.path.insert(0, str(HERE.parent / "shipment-planner"))
            from gateway import gateway
            stack.enter_context(gateway(container, output / "planner-transcript.jsonl"))
        if checkpoint.get("temporalImage"):
            stack.enter_context(temporal_service(container, checkpoint["temporalImage"]))
        if checkpoint.get("schedulerImage"):
            sys.path.insert(0, str(HERE.parents[3]))
            from cohesive_evals.runtime import durable_task_scheduler
            stack.enter_context(durable_task_scheduler(checkpoint["schedulerImage"], participant=container))
        kafka = writer = None
        if checkpoint.get("brokerTopic"):
            kafka = stack.enter_context(warehouse_broker(container, history=history))
        if checkpoint.get("cosmosSha256"):
            writer = stack.enter_context(warehouse_cosmos(
                container, cosmos_tool, previous / "cosmos.json.gz", checkpoint["cosmosSha256"],
            ))
        yield
        # Capture external state while the participant is still paused and the services are live.
        if writer:
            snapshot = write(writer, "snapshot")
            (output / "cosmos.json.gz").write_bytes(gzip.compress(json.dumps(snapshot).encode(), mtime=0))
        if kafka:
            record(output / "broker-records.json", records(kafka))


def tool_digest(directory):
    """Hash relative names and contents for a pinned read-only development tool."""
    assets = json.dumps(files(directory), sort_keys=True).encode()
    return hashlib.sha256(assets).hexdigest()


def cli_mounts(arm, directory, expected):
    """Mount the same isolated CLI on either Cohesive arm, never its sibling MCP server."""
    if arm not in ("cohesive", "cohesive-mcp") or directory.is_symlink():
        raise ValueError("Invalid SDK CLI arm or location")
    if any(item.is_symlink() for item in directory.rglob("*")) or tool_digest(directory) != expected:
        raise ValueError("Unpinned SDK CLI files")
    return ["-v", f"{directory}:/opt/cohesive:ro",
            "-v", f"{directory / 'cohesive'}:/usr/local/bin/cohesive:ro"]


def publication_mounts(directory, pins):
    """Bind verified author-only tools outside the writable starter in warehouse sessions."""
    targets = {"publication-test": "/usr/local/bin/publication-test",
               "rg": "/usr/local/bin/rg", "bash": "/usr/bin/dash"}
    if "verify-tests.sh" in pins:
        targets["verify-tests.sh"] = "/etc/profile.d/verify-tests.sh"
    if set(pins) not in ({"publication-test"}, set(targets)):
        raise ValueError("Unexpected publication tools")
    mounts = []
    for name, digest in pins.items():
        path = directory / name
        if path.is_symlink() or not path.is_file() or not path.stat().st_mode & 0o111:
            raise ValueError("Expected a regular executable")
        checked(path, digest)
        mounts.extend(["-v", f"{path}:{targets[name]}:ro"])
    return mounts


def check_server(launch, pins):
    """Reject changed MCP assets or container options, allowing local bind sources to move."""
    server = launch["mcpServers"]["cohesive"]
    args = server["args"]
    options = [server["command"], *[
        value.split(":", 1)[1] if value.startswith("/") and ":/" in value else value
        for value in args
    ]]
    if options != pins["containerOptions"]:
        raise ValueError("Unpinned MCP launch options")
    mount, = [arg.removesuffix(":/tool:ro") for arg in args if arg.endswith(":/tool:ro")]
    if tool_digest(Path(mount)) != pins["serverTreeSha256"]:
        raise ValueError("Unpinned MCP server files")


async def author(arm, roots, binary, output, template, base, stage=None, search=False,
                 partner=False, payment=False, forecast=False, expiry=False, cosmos_tool=None,
                 policy=ORIGINAL, author_image=None, node_image=None, node_task=None,
                 dotnet_test_instructions="You may use executable .NET test\nprojects.", claude=False,
                 sdk_lookup=False, dispatch_pins=None, catalog=None, workspace_tools=None, cli=None,
                 shell_runner=None):
    """Check the frozen inputs, run a single participant and capture its isolated database after quiescence."""
    if node_image and (author_image or arm not in ("conventional-typescript", "effect", "alchemy", "alchemy-native")):
        raise ValueError("Node preview requires a TypeScript condition")
    pinned_tools = None
    if workspace_tools is not None:
        if arm != "cohesive-mcp" or catalog or dispatch_pins or sdk_lookup or claude:
            raise ValueError("Expected the Codex workspace discovery condition")
        pinned_tools = workspace_tools
    if dispatch_pins is not None:
        pins = json.loads(dispatch_pins.read_bytes())
        checked(binary, pins["execServer"])
        pinned_tools = pins.get("tools")
    if sdk_lookup and arm != "cohesive-mcp":
        raise ValueError("SDK lookup requires the MCP arm")
    if expiry and not partner:
        raise ValueError("Partner expiry requires the reservation partner")
    if stage:
        source = roots / arm / "work"
        previous = stage / "evidence" / arm
        checkpoint = json.loads((previous / "checkpoint.json").read_text())
        manifest = checkpoint["source"]
        archive, digest = previous / "database.dump", checkpoint["databaseSha256"]
        task = stage / "task.md"
        search_digest = checkpoint.get("searchSha256")
        if search_digest and not search:
            raise ValueError("This checkpoint requires its inherited search cluster")
    else:
        source = roots / arm
        manifest = json.loads((roots / "inputs.json").read_text())[arm]
        archive, digest = seed_for("conventional" if node_image else arm)
        task = node_task if node_image and node_task else HERE / "partial-release.md"
        search_digest = None
        checkpoint = {}
    if files(source) != manifest:
        raise ValueError("Participant source differs from the qualified checkpoint")
    image = SDK
    environment = {}
    expected = checkpoint.get("authorImage") if stage else None
    if author_image != expected or (expected is not None and not re.fullmatch(r"sha256:[0-9a-f]{64}", expected)):
        raise ValueError("Author image must match the prepared checkpoint")
    if expected:
        image = expected
        environment = dict(authorImage=image)
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    shutil.copytree(source, work)
    for path in [work, *work.rglob("*")]:
        path.chmod(0o777 if path.is_dir() else 0o666)
    if node_image:
        image = node_image
        environment = dict(authorImage=image)
        if not claude:
            environment["execServerSha256"] = hashlib.sha256(binary.read_bytes()).hexdigest()
        extra = ["-e", "HOME=/tmp", "-e", "npm_config_offline=true"]
        packet = policy.prompt(task.read_text()) + """
Your writable application is in /work. The existing PostgreSQL database is on loopback.
Use the supplied PGHOST, PGPORT, PGUSER, PGPASSWORD and PGDATABASE variables.
The locked dependencies are installed offline at /node_modules. Use npm run build and npm test.
Keep dist/server.js as the compiled entry point. Provide the repeatable migration as
node dist/server.js --migrate. Document the migration and test commands in SUBMISSION.md.
"""
    else:
        extra = ["-e", "DOTNET_CLI_HOME=/tmp/dotnet", "-e", "NUGET_PACKAGES=/tmp/nuget",
                 "-e", "DOTNET_CLI_TELEMETRY_OPTOUT=1", "-e", "ConnectionStrings__Orders=" + CONNECTION]
        if dispatch_pins is not None and "discoveryCliSha256" in pins:
            digest_cli = pins["discoveryCliSha256"]
            extra.extend(cli_mounts(arm, base.parent / "cli", digest_cli))
            environment["discoveryCliSha256"] = digest_cli
        packet = policy.prompt(task.read_text()) + f"""
Your writable application is in /work. The old database is running on loopback and its connection string
is in ConnectionStrings__Orders. Use the pinned local NuGet feed. Include a reproducible migration
invocation in SUBMISSION.md, plus the commands to run your tests. {dotnet_test_instructions} For Cohesive code, use its Assurance and Simulation libraries for verification where applicable.
"""
    if "checkTiming" in checkpoint:
        if claude or shell_runner:
            raise ValueError("Check timing requires the Codex command trace")
        overlay = output / "check-overlay"
        extra.extend(check_timing.overlay(source / "check", overlay))
        environment["checkTiming"] = files(overlay)
        if environment["checkTiming"] != checkpoint["checkTiming"]:
            raise ValueError("Unexpected check timing overlay")
        # The read-only mount hides the checkout entry only during authoring.
        (work / "check").chmod(0o755)
    if "databasePreparation" in checkpoint:
        if checkpoint["databasePreparation"] != "vacuum-analyze":
            raise ValueError("Unknown database preparation")
        environment["databasePreparation"] = checkpoint["databasePreparation"]
    observations = {}
    if checkpoint.get("retainPublicationPasses"):
        if "publicationTools" not in checkpoint or claude:
            raise ValueError("Checkpoint capture requires the supported test command and controller")
        from passing_source import retain
        observations["completed"] = retain
        environment["retainPublicationPasses"] = True
    if "repairReservePercent" in checkpoint:
        if (checkpoint["repairReservePercent"] != 20 or policy.limit != 40000
                or policy.name != "uncached-plus-output" or "completed" not in observations):
            raise ValueError("Expected warehouse 80/20 repair policy")
        from repair_phase import handoff
        observations["repair"] = handoff(stage)
        environment["repairReservePercent"] = 20
        if "repairPolicy" in checkpoint:
            from conditional import Conditional, POLICIES
            name = checkpoint["repairPolicy"]
            if name not in POLICIES:
                raise ValueError("Unknown repair policy")
            environment["repairPolicy"] = name
            if name == "conditional":
                observations["repair"] = Conditional(stage.parents[1])
    if "publicationTools" in checkpoint:
        if arm != "cohesive-mcp" or not catalog or not search:
            raise ValueError("Expected the warehouse discovery arm")
        extra.extend(publication_mounts(stage / "tools", checkpoint["publicationTools"]))
        environment["publicationTools"] = checkpoint["publicationTools"]
    if author_image or node_image:
        extra.extend(arg for key, value in POSTGRES_ENV.items() for arg in ("-e", f"{key}={value}"))
    if payment:
        packet = packet.replace("{reservedOrderId}", checkpoint["reservedOrderId"])
    if checkpoint.get("temporalImage"):
        extra.extend(["-e", "TEMPORAL_ADDRESS=127.0.0.1:7233"])
        environment["temporalImage"] = checkpoint["temporalImage"]
    if checkpoint.get("paymentSha256"):
        if not (partner and payment):
            raise ValueError("The settlement checkpoint requires both providers")
        packet = packet.replace("{declinedOrderId}", checkpoint["declinedOrderId"])
    logical = bool(stage and checkpoint.get("logicalReplication"))
    if logical:
        extra += ["-e", "Shippable__PositionKey=" + checkpoint["fixturePositionKey"]]
    planner = bool(stage and checkpoint.get("productPlanner"))
    if planner:
        extra.extend(["-e", "Planner__Endpoint=http://127.0.0.1:8484", "-e", "Planner__Model=dispatch-planner"])
    scheduler = checkpoint.get("schedulerImage") if stage else None
    if scheduler:
        extra.extend(["-e", "ConnectionStrings__Scheduler=Endpoint=http://127.0.0.1:8080;TaskHub=default;Authentication=None"])
    mcp = None
    watcher = None
    discovery = None
    if cli is not None:
        if arm != "cohesive" or catalog or workspace_tools or sdk_lookup or dispatch_pins:
            raise ValueError("Expected standalone Cohesive CLI access")
        tool, wrapper = cli
        extra.extend(["-v", f"{tool}:/sdk-cli:ro", "-v", f"{wrapper}:/usr/local/bin/cohesive:ro"])
        packet += "The offline cohesive CLI is available. Use cohesive lookup SYMBOL for SDK signatures and guidance.\n"
    if catalog is not None:
        # Catalog-only discovery needs no candidate export or refresh watcher.
        if arm != "cohesive-mcp" or dispatch_pins or sdk_lookup:
            raise ValueError("Catalog access requires the dedicated tools arm")
        discovery, mounts = catalog(work)
        extra.extend(mounts)
        packet += "The cohesive command and Cohesive MCP tools are available locally. Use the offline catalog, without an application snapshot.\n"
        pinned_tools = discovery["tools"]
        if not claude:
            mcp = output / "mcp.json"
            record(mcp, dict(mcpServers=dict(cohesive=discovery["server"])))
    elif arm == "cohesive-mcp":
        if workspace_tools is not None:
            extra.extend(["-v", f"{template.parent / 'cli'}:/sdk-cli:ro",
                          "-v", f"{template.parent / 'cohesive'}:/usr/local/bin/cohesive:ro"])
            packet += "The cohesive CLI and Cohesive MCP tools are available locally.\n"
        controls = output / "control"
        controls.mkdir(mode=0o777)
        controls.chmod(0o777)
        published = output / "published"
        await asyncio.to_thread(refresh, work, template, published)
        mcp = output / "mcp.json"
        server = server_manifest(work, template, published, base)
        if dispatch_pins is not None:
            check_server(server, pins)
        record(mcp, server)
        extra.extend(["-v", f"{controls}:/semantic-refresh"])
        packet += """
Semantic MCP tools inspect this application's model. After editing the model, run
touch /semantic-refresh/request and wait for that request file to disappear. Then read
/semantic-refresh/result and check for Ready before inspecting the new snapshot.
"""
    if "recoveryHostSha256" in checkpoint:
        environment["recoveryHostSha256"] = checkpoint["recoveryHostSha256"]
    bounded = "shellOutput" in checkpoint
    if bounded:
        if arm != "cohesive" or image != SDK or checkpoint["shellOutput"] != output_policy():
            raise ValueError("Unexpected shell output configuration")
        environment["shellOutput"] = output_policy()
        extra.extend(output_mounts(output, image, claude))
    launch, model = controller, MODEL
    if shell_runner:
        if claude or mcp is not None or bounded:
            raise ValueError("Shell-only runners require an independent shell without semantic tools or output filters")
        model, version = shell_runner.model, shell_runner.version
    elif claude:
        from cohesive_evals.harness import claude as claude_author

        launch, model = claude_author.controller, claude_author.MODEL
        version = subprocess.check_output(["claude", "--version"], text=True).strip()
        if version != claude_author.VERSION:
            raise ValueError("Claude Code version differs from the admitted version")
    else:
        version = subprocess.check_output(["codex", "--version"], text=True).strip()
    record(output / "dispatch.json", dict(arm=arm, model=model, seconds=SECONDS, tokens=policy.limit,
           tokenPolicy=policy.name, **environment,
           packet=packet, databaseSha256=digest, source=manifest,
           controller=version))
    if dispatch_pins is not None:
        checked(output / "dispatch.json", pins["dispatchSha256"][arm])
    if mcp is not None and catalog is None:
        watcher = asyncio.create_task(refresh_requests(work, template, published, controls))
    options = {} if claude else dict(sdk_lookup=sdk_lookup, pinned_tools=pinned_tools)
    try:
        participant = (shell_runner.workspace(work, image, extra) if shell_runner else
                       launch(work, binary, model, mcp, writable=True, extra_args=extra,
                              image=image, **options))
        async with participant as (app, container, thread, env, exposed):
            paused = False
            try:
                if catalog and discovery.get("publicationTemplate"):
                    # Install before the turn, in the disposable CLI home shared with the author.
                    subprocess.run(["docker", "exec", container, "dotnet", "new", "install",
                                    "/sdk-cli/templates/publication-test"], check=True, timeout=60)
                    subprocess.run(["docker", "exec", container, "dotnet", "new", "cohesive-publication-test",
                                    "--help"], check=True, timeout=30, stdout=subprocess.DEVNULL)
                with session_services(
                    container, archive, digest, output, checkpoint, search=search, partner=partner,
                    expiry=expiry, payment=payment, forecast=forecast, cosmos_tool=cosmos_tool,
                ):
                    if shell_runner:
                        report = await shell_runner.run(container, packet, output, policy, SECONDS)
                    elif claude:
                        report = await claude_author.run(container, packet, output, policy, SECONDS, bounded=bounded,
                                                         discovery=discovery)
                    else:
                        report = await run_codex(app, thread, env, packet, output, policy, **observations)
                        if "checkTiming" in checkpoint:
                            report["checkTiming"] = check_windows(container, output / "events.jsonl")
                    # PostgreSQL occupies a separate container and remains available for the evaluator's dump.
                    subprocess.run(["docker", "pause", container], check=True, stdout=subprocess.DEVNULL)
                    paused = True
                    record(output / "session.json", dict(report, tools=exposed))
            finally:
                if paused:
                    subprocess.run(["docker", "unpause", container], check=True, stdout=subprocess.DEVNULL)
    finally:
        if watcher:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
    final = dict(databaseSha256=hashlib.sha256((output / "database.dump").read_bytes()).hexdigest())
    if logical:
        final.update(logicalReplication=True,fixturePositionKey=checkpoint["fixturePositionKey"])
    if search:
        final["searchSha256"] = hashlib.sha256((output/"search.tar.gz").read_bytes()).hexdigest()
    for filename in ("cosmos.json.gz", "broker-records.json"):
        if (output / filename).exists():
            final[filename] = hashlib.sha256((output/filename).read_bytes()).hexdigest()
    record(output / "checkpoint.json", final)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=("conventional", "cohesive", "cohesive-mcp"))
    for name in ("roots", "binary", "output", "template", "base"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--stage", type=Path)
    parser.add_argument("--dispatch-pins", type=Path, help="Verify execution server and dispatch hashes before inference")
    parser.add_argument("--author-image", help="Local image ID from the prepared checkpoint")
    parser.add_argument("--sdk-lookup", action="store_true", help="Require the additional read-only sdk tool")
    parser.add_argument("--warehouse-search", action="store_true")
    parser.add_argument("--cosmos-tool", type=Path)
    parser.add_argument("--reservation-partner", action="store_true")
    parser.add_argument("--payment-processor", action="store_true")
    parser.add_argument("--forecast-service", action="store_true")
    parser.add_argument("--partner-expiry", action="store_true")
    budgets = parser.add_mutually_exclusive_group()
    budgets.add_argument("--calibration-budget", dest="policy", action="store_const", const=CALIBRATION,
                         help="Use the fixed uncached input plus output rehearsal budget")
    budgets.add_argument("--growth-budget", dest="policy", action="store_const", const=GROWTH,
                         help="Count positive context growth and all output regardless of cache reuse")
    parser.set_defaults(policy=ORIGINAL)
    args = parser.parse_args()
    asyncio.run(author(
        args.arm, args.roots.resolve(), args.binary.resolve(), args.output.resolve(),
        args.template.resolve(), args.base.resolve(),
        dispatch_pins=args.dispatch_pins, policy=args.policy, author_image=args.author_image,
        sdk_lookup=args.sdk_lookup,
        cosmos_tool=args.cosmos_tool.resolve() if args.cosmos_tool else None,
        stage=args.stage.resolve() if args.stage else None,
        search=args.warehouse_search, partner=args.reservation_partner,
        payment=args.payment_processor, forecast=args.forecast_service, expiry=args.partner_expiry,
    ))
