"""Add the same locked search client to all participants and the published adapter to native participants."""
import argparse
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"driver"))
from participant import files
from sdk_release import checked


def extend_feed(work, arm, feed, cache, manifest_sha256):
    """Stage search clients and the native adapter in one workspace after checking the release."""
    clients = (("Elastic.Clients.Elasticsearch", "8.19.13"), ("Elastic.Transport", "0.10.1"),
               ("Microsoft.CSharp", "4.7.0"))
    for name, version in clients:
        filename = f"{name}.{version}.nupkg"
        shutil.copyfile(cache / name.lower() / version / filename.lower(), work / "packages" / filename)
    if arm != "conventional":
        manifest = checked(feed / "dependency-manifest.json", manifest_sha256)
        packages = json.loads(manifest.read_bytes())["packages"]
        adapter, = [item for item in packages if item["file"].startswith("Cohesive.Adapters.Elastic.")]
        source = checked(feed / adapter["file"], adapter["sha256"])
        shutil.copyfile(source, work / "packages" / source.name)


def stage(root, feed, cache):
    """Extend the original pilot inputs and record package hashes in each dispatchable checkpoint."""
    for arm in ("conventional", "cohesive", "cohesive-mcp"):
        folder = root / arm
        work = folder / "work"
        extend_feed(work, arm, feed, cache, "edb808a09faae4271ec491633e62e73f8d7d084fca91c59acca3cce9e35af92b")
        checkpoint = json.loads((folder/"checkpoint.json").read_text())
        checkpoint["source"] = files(work)
        for dest in (folder,HERE/"evidence"/arm):
            (dest/"checkpoint.json").write_text(json.dumps(checkpoint,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("feed",type=Path)
    parser.add_argument("--cache",type=Path,default=Path.home()/".nuget/packages")
    args=parser.parse_args()
    stage(args.root,args.feed,args.cache)
