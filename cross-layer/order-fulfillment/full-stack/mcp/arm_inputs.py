"""Create equal lifecycle authoring trees from one qualified step-zero host and the released SDK assets."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
VERSION = "0.1.0-eval.e1201f16"


def digest(path):
    """Hash exact bytes so an on/off difference cannot hide in a dependency."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree(root):
    """Describe every participant file after removing transient build outputs."""
    return {p.relative_to(root).as_posix(): digest(p) for p in sorted(root.rglob("*")) if p.is_file()}


def prepare(host, feed, output):
    """Build a fresh common tree, verify published hashes, and copy only participant-visible files."""
    expected_manifests = {
        "dependency-manifest.json": "a7dcd6c568c7d9d7f0026ae4c0e82e6d01f494603df9cce308fda6b6aabd425f",
        "development-tools.sha256": "1f9b35d35a40f058293e33e523387a14eb4f17a18bd24e07b273b38d365eb1f3",
    }
    for name, checksum in expected_manifests.items():
        if digest(feed / name) != checksum:
            raise ValueError(f"Release manifest mismatch: {name}")
    output.mkdir(parents=True, exist_ok=False)
    on = output / "cohesive-mcp"
    on.mkdir()
    for name in ("Directory.Build.props", "global.json", "NuGet.config", "CONTRACT.md", "schemas.json", "seed.schema.json"):
        shutil.copy2(host / name, on / name)
    shutil.copytree(host / "src", on / "src", ignore=shutil.ignore_patterns("bin", "obj"))
    shutil.copytree(HERE / "Development", on / "Development", ignore=shutil.ignore_patterns("bin", "obj"))
    shutil.copy2(HERE / "DEVELOPMENT.md", on)
    app = on / "src/Fulfillment.Application/Fulfillment.Application.csproj"
    app.write_text(re.sub(r'0\.1\.0-eval\.[0-9a-f]+', VERSION, app.read_text()))
    manifest = json.loads((feed / "dependency-manifest.json").read_text())
    if manifest["packageVersion"] != VERSION:
        raise ValueError("Unexpected SDK pin")
    packages = {p["file"]: p["sha256"] for p in manifest["packages"]}
    for line in (feed / "development-tools.sha256").read_text().splitlines():
        checksum, name = line.split()
        # Only the host-side MCP arm may launch the server; its executable is
        # deliberately outside the shared participant dependency feed.
        if not name.startswith("Cohesive.Adapters.Mcp.Development."):
            packages[name] = checksum
    (on / "packages").mkdir()
    for name, checksum in sorted(packages.items()):
        if Path(name).name != name or digest(feed / name) != checksum:
            raise ValueError(f"Invalid dependency: {name}")
        shutil.copy2(feed / name, on / "packages" / name)
    (on / "dependency-manifest.json").write_text(json.dumps(dict(sourceRevision=manifest["sourceRevision"],
        packageVersion=VERSION, packages=[dict(file=k,sha256=v) for k,v in sorted(packages.items())]), indent=2) + "\n")
    subprocess.run(["dotnet", "restore", "--force-evaluate", "Development"], cwd=on, check=True)
    for project in (app.parent, on / "Development"):
        shutil.rmtree(project / "obj")
    off = output / "cohesive"
    shutil.copytree(on, off)
    inputs = tree(on)
    if tree(off) != inputs:
        raise RuntimeError("Participant trees differ")
    (output / "participant-hashes.json").write_text(json.dumps(inputs, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("host", "feed", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    prepare(args.host.resolve(), args.feed.resolve(), args.output.resolve())
