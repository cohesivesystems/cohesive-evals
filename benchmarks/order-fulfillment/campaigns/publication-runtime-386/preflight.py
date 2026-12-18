"""Check live CLI and MCP state on a separate restore, then grade the unchanged #384 reference port."""
import asyncio
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1] / "tasks/publication-telemetry"), str(HERE.parent / "warehouse-capture-351")]
from checkpoint import DOTNET, carried_database, compiled_host, read_json, record, sql
from cohesive_evals.harness import codex
from parity import check, TOOLS
from runtime_tools import ENV, TARGET, live_server
from sdk_release import relock
from telemetry import grade
from transfer import catalog


async def verify(root, work, host, db, performance=None, *, compact=False, cloning=False, navigation=False):
    """Exercise identical selectors before and after committed direct and indirect writes."""
    config, mounts = catalog(root, work)
    extra = performance.ENV if performance else []
    server = live_server(config["server"], host, extra)
    proc = await asyncio.create_subprocess_exec(server["command"], *server["args"], stdin=-1, stdout=-1, limit=16777216)

    async def compare(serial, name, **args):
        """Reject missing structured results or disagreement with the installed CLI."""
        reply = await codex.rpc(proc, serial, "tools/call", dict(name=name, arguments=args), jsonrpc=True)
        if reply.get("isError"):
            raise ValueError(reply["content"])
        flags = [part for key, value in args.items() for part in ("--" + key, value)]
        command = ["docker", "run", "--rm", "--network", "container:" + host, "--read-only",
                   "--cap-drop", "ALL", "--user", "1654:1654", "--tmpfs", "/tmp", "-e", "DOTNET_CLI_HOME=/tmp",
                   *ENV, *extra, *mounts, codex.SDK, "cohesive", name, *flags]
        result = json.loads(subprocess.check_output(command, text=True, timeout=40))
        if reply["structuredContent"] != result:
            raise ValueError(f"CLI/MCP disagreement on {name}")
        return result

    try:
        await codex.rpc(proc, 1, "initialize", dict(protocolVersion="2025-06-18", capabilities={},
                        clientInfo=dict(name="warehouse", version="1")), jsonrpc=True)
        proc.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        listing = await codex.rpc(proc, 2, "tools/list", {}, jsonrpc=True)
        expected = [*TOOLS, "database", "publication"]
        if performance:
            expected.append("performance")
        if compact:
            expected.append("lookup_many")
        if cloning:
            expected.append("cloning")
        if navigation:
            expected.append("navigate")
        if sorted(tool["name"] for tool in listing["tools"]) != sorted(expected):
            raise ValueError("Unexpected live tool inventory")
        relation = await compare(3, "database", relation="picking_line")
        if relation["selected"] != "public.picking_line":
            raise ValueError("Short relation did not resolve")
        before = await compare(4, "publication")
        if (before["target"], before["publication"], before["state"], before["activeGeneration"]) != (
                TARGET, "warehouse/picks", "Active", "g1"):
            raise ValueError(before)
        evidence = {}
        if cloning:
            state = await compare(11, "cloning")
            if not state["canCreateDatabase"] or not state["canUseAsTemplate"] or state["preparedTransactions"] or state["readOnlyByDefault"]:
                raise ValueError("Unexpected clone prerequisites")
            evidence["cloning"] = state
        if performance:
            evidence["performance"] = await performance.costs(compare)
        sql(db, """UPDATE picking_stock SET units=units WHERE (location,sku) IN
                   (SELECT location,sku FROM picking_stock ORDER BY location,sku LIMIT 1);
                   UPDATE picking_line SET quantity=quantity WHERE id IN
                   (SELECT id FROM picking_line ORDER BY id LIMIT 1);""")
        after = await compare(5, "publication", id="warehouse/picks")
        for field in ("pendingInputs", "pendingChanges"):
            if after[field] != before[field] + 1:
                raise ValueError((before, after))
        if performance:
            evidence["routes"] = await performance.routes(compare, before["captureColumns"])
        return dict(before=before, after=after, relation=relation["selected"], **evidence)
    finally:
        proc.stdin.close()
        await codex.terminate(proc)


def qualify(root, previous, performance=None, *, trace=False, outbox=False, compact=False, cloning=False):
    """Check packaged discovery, restoring pristine stores separately for the application grade."""
    work = root / "trees/cohesive-mcp/work"
    examples = ["CaptureContext", "ElasticPublicationFixture"]
    if trace:
        examples.append("ExecuteTaggedAsync")
        if outbox:
            examples.append("PublicationOutbox")
        if not (root / "control").is_dir():
            raise ValueError("Apply the #395 control patch and relock the tests first")
    asyncio.run(check(root, work=work, examples=examples, database=True, compact=compact))
    parent = root / "stages/cohesive-mcp/evidence/cohesive-mcp"
    with compiled_host(work, runtime=DOTNET) as (host, build):
        build.check_returncode()
        with carried_database(host, parent / "database.dump", read_json(parent / "checkpoint.json")["databaseSha256"]) as db:
            live = asyncio.run(asyncio.wait_for(verify(root, work, host, db, performance, compact=compact, cloning=cloning), timeout=120))
    evidence = read_json(root / "parity.json")
    record(root / "parity.json", dict(evidence, live=live))
    print(live, flush=True)
    control = root / "control"
    if not control.exists():
        shutil.copytree(work, control)
        for file in (previous / "control/src/Fulfillment.Application").glob("*.cs"):
            shutil.copyfile(file, control / "src/Fulfillment.Application" / file.name)
        shutil.copytree(previous / "control/tests", control / "tests")
        tests = "tests/Warehouse.Publication.Tests"
        project = next((control / tests).glob("*.csproj"))
        project.write_text(project.read_text().replace("ca46a6c4", "16564687"))
        relock(control, tests)
    result = grade(root, "cohesive-mcp", control)
    record(root / "reference.json", result)
    print(result["kind"], result.get("reads"), flush=True)


if __name__ == "__main__":
    levels = ["--performance", "--trace", "--outbox", "--compact", "--cloning"]
    if sys.argv[3:] and (len(sys.argv) != 4 or sys.argv[3] not in levels):
        raise ValueError("Unknown qualification option")
    enabled = levels[:levels.index(sys.argv[3]) + 1] if sys.argv[3:] else []
    extension = None
    if enabled:
        sys.path.insert(0, str(HERE.parent / "publication-performance-393"))
        import performance_tools as extension
    qualify(Path(sys.argv[1]), Path(sys.argv[2]), extension, trace="--trace" in enabled,
            outbox="--outbox" in enabled, compact="--compact" in enabled, cloning="--cloning" in enabled)
