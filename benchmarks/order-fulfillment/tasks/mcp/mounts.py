"""Generate a host-side stdio MCP launch manifest for the one arm receiving semantic tools."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

IMAGE = "mcr.microsoft.com/dotnet/aspnet@sha256:f1126d438ccc359f51cc6d4701a8deae513856cf10f5fe645d29ea6403dcac6b"


def extract_tool(feed, package_id, destination):
    """Verify a published .NET tool and extract its runtime files into a new directory."""
    version = json.loads((feed / "dependency-manifest.json").read_text())["packageVersion"]
    name = f"{package_id}.{version}.nupkg"
    if Path(name).name != name:
        raise ValueError("Invalid tool filename")
    expected = dict(line.split()[::-1] for line in (feed / "development-tools.sha256").read_text().splitlines())
    package = feed / name
    if hashlib.sha256(package.read_bytes()).hexdigest() != expected[name]:
        raise ValueError(f"Tool hash mismatch for {package_id}")
    destination.mkdir(parents=True, exist_ok=False)
    with ZipFile(package) as archive:
        for entry in archive.namelist():
            if entry.startswith("tools/net10.0/any/") and not entry.endswith("/"):
                relative = Path(entry).relative_to("tools/net10.0/any")
                if ".." in relative.parts:
                    raise ValueError(f"Invalid tool asset {entry}")
                target = destination / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as stream:
                    stream.write(archive.read(entry))
    if not (destination / f"{package_id}.dll").is_file():
        raise ValueError(f"Missing entry point for {package_id}")


def configure(workspaces, feed):
    """Verify the tool package and expose only the on-arm workspace to the read-only server."""
    server = workspaces / "host-only" / "server"
    extract_tool(feed, "Cohesive.Adapters.Mcp.Development", server)
    args = ["run", "--rm", "-i", "--network", "none", "--read-only", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges", "--tmpfs", "/tmp", "-v", f"{server}:/tool:ro",
            "-v", f"{workspaces / 'cohesive-mcp'}:/work:ro", IMAGE, "dotnet",
            "/tool/Cohesive.Adapters.Mcp.Development.dll", "/work", "artifacts/development.json"]
    for arm, servers in (("cohesive", {}), ("cohesive-mcp", {"cohesive": {"command":"docker", "args":args}})):
        (workspaces / "host-only" / f"{arm}.json").write_text(json.dumps({"mcpServers":servers}, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspaces", type=Path)
    parser.add_argument("feed", type=Path)
    args = parser.parse_args()
    configure(args.workspaces.resolve(), args.feed.resolve())
