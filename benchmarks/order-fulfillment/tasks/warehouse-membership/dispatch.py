"""Seal the actual dispatch packet before inference and run one bounded, isolated author."""
import argparse
import asyncio
from pathlib import Path
import tempfile

from author_session import GROWTH, author, record, tool_digest
from cohesive_evals.evidence import read_json, sha
from refresh import server_manifest

ARMS = ("conventional", "cohesive", "cohesive-mcp")
TOOLS = ["check", "compare", "compatibility", "impact", "inspect", "learn", "lookup",
         "references", "resolve", "workspace"]
SERVER = "f8fa755640761ebe3d235b3c0e2f71fabbce008194595e7ec3f5a1126ebcf93d"


def settings(root, arm, binary, output, pins):
    """Use one controller policy. The semantic server is visible only to the third arm."""
    if arm == "cohesive-mcp":
        expected = read_json(pins).get("exporterSha256")
        if expected != tool_digest(root / "template/Development"):
            raise ValueError("Seal the exact offline exporter before MCP dispatch")
    stage = root / "stage"
    checkpoint = read_json(stage / "evidence" / arm / "checkpoint.json")
    return dict(arm=arm, roots=root / "inputs", binary=binary, output=output, stage=stage,
                template=root / "template", base=root / "host-only/cohesive-mcp.json", search=True,
                partner=True, payment=True, expiry=True, policy=GROWTH, author_image=checkpoint["authorImage"],
                dispatch_pins=pins)


async def seal(root, binary, arm, destination):
    """Generate a dispatch with a deliberately impossible digest so the driver stops before inference."""
    pins = dict(execServer=SERVER, dispatchSha256={arm: "pending"})
    if arm != "conventional":
        pins["discoveryCliSha256"] = tool_digest(root / "host-only/cli")
    if arm == "cohesive-mcp":
        launch = server_manifest(root / "inputs" / arm / "work", root / "template",
                                 root / "snapshot", root / "host-only/cohesive-mcp.json")
        server = launch["mcpServers"]["cohesive"]
        pins.update(tools=TOOLS, exporterSha256=tool_digest(root / "template/Development"),
                    serverTreeSha256=tool_digest(root / "host-only/server"),
                    containerOptions=[server["command"], *[
                        arg.split(":", 1)[1] if arg.startswith("/") and ":/" in arg else arg
                        for arg in server["args"]]])
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        record(directory / "pins.json", pins)
        output = directory / "session"
        try:
            await author(**settings(root, arm, binary, output, directory / "pins.json"))
        except ValueError as error:
            if str(error) != "Incorrect release digest for dispatch.json":
                raise
        else:
            raise RuntimeError("Expected dispatch pin verification before controller startup")
        pins["dispatchSha256"][arm] = sha(output / "dispatch.json")
        record(destination, pins)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("binary", type=Path)
    parser.add_argument("arm", choices=ARMS)
    parser.add_argument("--seal", action="store_true")
    args = parser.parse_args()
    run = args.root.resolve()
    binary = args.binary.resolve()
    pin = run / (args.arm + ".json")
    if args.seal:
        asyncio.run(seal(run, binary, args.arm, pin))
    else:
        asyncio.run(author(**settings(run, args.arm, binary, run / "sessions" / args.arm, pin)))
