"""Offer the same verified offline product MCP packages to all three isolated participants."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "driver"))
from participant import files


def admit(root, cache, arm):
    """Extend only the feed and pin the qualified source, dependencies and database for dispatch."""
    start = root / arm
    source = start / "work"
    facts = json.loads((start / "checkpoint.json").read_text())
    packages = json.loads((HERE / "product-mcp.lock.json").read_text())["dependencies"]["net10.0"]
    for name, entry in packages.items():
        version = entry["resolved"]
        file = cache / name.lower() / version / f"{name.lower()}.{version}.nupkg"
        metadata = json.loads((file.parent / ".nupkg.metadata").read_text())
        archive_digest = base64.b64encode(hashlib.sha512(file.read_bytes()).digest()).decode()
        if (metadata["contentHash"] != entry["contentHash"]
                or archive_digest != file.with_suffix(".nupkg.sha512").read_text().strip()):
            raise ValueError(f"Package failed its locked digest: {name}")
        dest = source / "packages" / f"{name}.{version}.nupkg"
        shutil.copyfile(file, dest)
    facts["source"] = files(source)
    out = HERE / "evidence" / arm
    out.mkdir(parents=True, exist_ok=True)
    (out / "checkpoint.json").write_text(json.dumps(facts, indent=2) + "\n")
    shutil.copyfile(start / "database.dump", out / "database.dump")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--cache", type=Path, default=Path.home() / ".nuget/packages")
    args = parser.parse_args()
    for condition in ("conventional", "cohesive", "cohesive-mcp"):
        admit(args.root, args.cache, condition)
