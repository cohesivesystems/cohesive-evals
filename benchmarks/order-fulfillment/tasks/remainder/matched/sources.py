"""Reconstruct the v6 workspaces and local-transition reference builds from admitted sources."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness.sandbox import files

HERE = Path(__file__).resolve().parent
TASK = HERE.parent
DRIVER = TASK.parent / "driver"
sys.path.insert(0, str(DRIVER))
from sdk_release import checked, relock

PROJECT = "src/Fulfillment.Application"
LOCK = PROJECT + "/packages.lock.json"
REFERENCE = read_json(TASK / "evidence/local-transactions.json")


def patch(work, path):
    """Apply exactly the archived patch, with no automatic conflict resolution."""
    subprocess.run(["git", "apply", "--no-index", path], cwd=work, check=True)


def starter(root, feed, output, arm):
    """Select only checkpoint files, verifying application code after partial release."""
    native = arm == "cohesive"
    source = read_json(TASK / "evidence" / arm / "checkpoint.json")["source"]
    work = output / "starter" / arm
    work.mkdir(parents=True)
    manifest = TASK.parent / "checkpoint/lifecycle-authoring/sdk/dependency-manifest.json"
    packages = {entry["file"]: entry["sha256"] for entry in read_json(manifest)["packages"]}
    for name, digest in source.items():
        target = work / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if native and "b38e6b49.nupkg" in name:
            filename = target.name.replace("b38e6b49", REFERENCE["sdkRevision"][:8])
            shutil.copyfile(checked(feed / filename, packages[filename]), target.with_name(filename))
        else:
            origin = root / arm / name
            if origin.is_symlink():
                raise ValueError(f"Unexpected source link {name}")
            if name.endswith(".csproj") and native:
                # Transfer-01 used a different SDK revision and identical project references.
                prior = origin.read_bytes().replace(b"discovery246", b"b38e6b49")
                target.write_bytes(prior)
                checked(target, digest)
                target.write_bytes(prior.replace(b"b38e6b49", REFERENCE["sdkRevision"][:8].encode()))
            elif native and name == LOCK:
                target.touch()
            else:
                shutil.copyfile(origin, target)
    patch(work, TASK.parent / "partial-release/host.patch" if native else
          DRIVER / "evidence/partial-release-01/conventional/submission.patch")
    for name, digest in source.items():
        if not (native and ("b38e6b49.nupkg" in name or name.endswith(".csproj") or name == LOCK)):
            checked(work / name, digest)
    if native:
        relock(work, PROJECT)
    checked(work / LOCK, REFERENCE["arms"][arm]["packageLockSha256"])
    return work


def prepare(root, feed, output):
    """Keep clean task inputs apart from the repaired solutions that will be timed."""
    output.mkdir(parents=True)
    for arm in ("conventional", "cohesive"):
        source = starter(root, feed, output, arm)
        work = output / arm
        shutil.copytree(source, work)
        if arm == "conventional":
            patch(work, TASK / "evidence/conventional/session/submission.patch")
        patch(work, TASK / "repairs" / (arm + ".patch"))
        dump(output / (arm + ".json"), files(work))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("dotnet", "feed", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    prepare(args.dotnet.resolve(), args.feed.resolve(), args.output.resolve())
