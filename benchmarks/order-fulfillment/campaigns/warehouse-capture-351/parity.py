"""Check typed capture examples and signatures through both published tools without inference."""
import asyncio
import subprocess
import sys
from pathlib import Path

from cohesive_evals.harness import codex
from transfer import catalog, read_json, record, sha

TOOLS = read_json(Path(__file__).with_name("pins.json"))["tools"]


async def check(root, *, work=None, examples=("WatchMapped", "WatchMappedThrough")):
    """Fail on inventory drift, stale inputs or mismatched examples and method details."""
    work = work or root / "trees/search-cutover/cohesive-mcp/work"
    config, mounts = catalog(root, work)
    server = config["server"]
    snapshot = sha(root / "packages.json")
    proc = await asyncio.create_subprocess_exec(server["command"], *server["args"],
                                                stdin=-1, stdout=-1, limit=16777216)
    evidence = dict(snapshot=snapshot, examples={})

    async def call(serial, name, **arguments):
        """Require structured content for a successful MCP response."""
        result = await codex.rpc(proc, serial, "tools/call", dict(name=name, arguments=arguments), jsonrpc=True)
        if result.get("isError"):
            raise ValueError(result["content"])
        return result["structuredContent"]

    try:
        await codex.rpc(proc, 1, "initialize", dict(protocolVersion="2025-06-18", capabilities={},
                                                   clientInfo=dict(name="warehouse", version="1")), jsonrpc=True)
        proc.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        listing = await codex.rpc(proc, 2, "tools/list", {}, jsonrpc=True)
        if sorted(tool["name"] for tool in listing["tools"]) != TOOLS:
            raise ValueError("Unexpected tool inventory")
        from repair_panel import cli

        for serial, name in enumerate(examples, 3):
            example = await call(serial, "learn", topic="typed-capture", example=name)
            lookup = await call(serial + len(examples), "lookup", symbol=name, expectedSnapshot=snapshot)
            if lookup["changedInputs"] or lookup["snapshotId"] != snapshot:
                raise ValueError("Stale package snapshot")
            result = cli(root, work, "lookup", name)
            if result != lookup["result"] or not result["items"] or "typed-capture" not in result["guidance"]:
                raise ValueError(f"Lookup mismatch for {name}")
            command = ["docker", "run", "--rm", "--network", "none", "--read-only", "--user", "1654:1654",
                       "--cap-drop", "ALL", "--tmpfs", "/tmp", "-e", "DOTNET_CLI_HOME=/tmp",
                       *mounts, codex.SDK, "cohesive", "snippet", name]
            snippet = subprocess.check_output(command, text=True, timeout=60).strip()
            if snippet != example["content"].strip() or (f"new {name}(" if name == "ElasticPublicationFixture" else f".{name}<") not in snippet:
                raise ValueError(f"Example mismatch for {name}")
            evidence["examples"][name] = dict(content=snippet, method=result["items"][0]["signature"])
        record(root / "parity.json", evidence)
    finally:
        proc.stdin.close()
        await codex.terminate(proc)


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(check(Path(sys.argv[1]).resolve()), timeout=120))
