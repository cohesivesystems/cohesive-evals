"""Compile unmodified mixed fulfillment deployments and the SDK's live receipt probe."""
import argparse
from importlib import import_module
import json
from pathlib import Path
import shutil
import tarfile
from tempfile import TemporaryDirectory

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.runtime import capture, run

HERE = Path(__file__).resolve().parent
PIN = import_module("benchmarks.order-fulfillment.durability.lean-rust.prepare").PIN

PROFILES = ("Mixed", "BySku", "ByScopeSku")
REFERENCE = "BenchmarkDeployment"
# The SDK owns the loopback gateway, its local emulator key and its helper imports.
TRANSPORT = ("rust/examples/realization.py", "rust/examples/fulfillment/check.py",
             "lean/Tests/Live.py", "lean/Tests/Aggregates.py", "lean/Tests/Placement.py",
             "eng/materialization-harness/harness.sh")
EXTRA_PATHS = tuple(name for name in TRANSPORT if name.startswith("eng/"))


def hashes(folder):
    """Bind each executable, deployment, transport and source input to this build."""
    files = ["production", "probe", "build.log", *TRANSPORT,
             *(name + ".cohesive" for name in (*PROFILES, REFERENCE))]
    return {name: sha(folder / name) for name in files} | {
        name: sha(HERE / name) for name in ("mixed_build.py", "Boundary.lean")
    }


def verify(folder):
    """Refuse a different SDK or changed inputs before and after a run."""
    manifest = read_json(folder / "build.json")
    if manifest["runtime"] != PIN or manifest["hashes"] != hashes(folder):
        raise ValueError("Rebuild the mixed-store fixtures")
    return manifest


def build(repo, folder):
    """Export the committed tree only. Keep the test binary separate from the serving host."""
    folder.mkdir(parents=True)
    with TemporaryDirectory() as temp, (folder / "build.log").open("w") as log:
        root = Path(temp)
        archive = root / "sources.tar"
        run("git", "-C", repo, "archive", "-o", archive, PIN, "lean", "rust", *EXTRA_PATHS)
        with tarfile.open(archive) as files:
            files.extractall(root, filter="data")
        for name in TRANSPORT:
            destination = folder / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / name, destination)
        lean, rust = root / "lean", root / "rust"
        target = rust / "target"

        def compile_at(path, *args):
            """Bound a setup step and retain diagnostics separately from provider evidence."""
            run(*args, cwd=path, stdout=log, stderr=log, timeout=900)

        compile_at(lean, "lake", "build", "Examples.Proofs.Realization", "Examples.Proofs.Storage",
                   *("Examples." + name for name in (*PROFILES, REFERENCE)))
        compile_at(lean, "lake", "env", "lean", HERE / "Boundary.lean")
        options = ["--locked", "--features", "databases", "--target-dir", target]
        compile_at(rust, "cargo", "build", *options, "--example", "fulfillment", "--bin", "cohesive")
        cli = target / "debug/cohesive"
        shutil.copy2(target / "debug/examples/fulfillment", folder / "production")
        for name in (*PROFILES, REFERENCE):
            compile_at(lean, cli, "deployment", f"Examples/{name}.lean", folder / f"{name}.cohesive")
        # Cargo identifies the probe without relying on target filenames or glob order.
        with (folder / "cargo.jsonl").open("w") as messages:
            run("cargo", "test", *options, "--lib", "--no-run", "--message-format=json",
                cwd=rust, stdout=messages, stderr=log, timeout=900)
        records = map(json.loads, (folder / "cargo.jsonl").read_text().splitlines())
        probe, = [r["executable"] for r in records
                  if r["reason"] == "compiler-artifact" and r.get("executable") and r["profile"]["test"]]
        shutil.copy2(probe, folder / "probe")
        log.flush()
        dump(folder / "build.json", dict(
            runtime=PIN, sourceArchive=sha(archive), compiler=sha(cli), lock=sha(rust / "Cargo.lock"),
            lean=capture("lake", "env", "lean", "--version", cwd=lean),
            rust=capture("rustc", "--version"), z3=capture("z3", "--version"), hashes=hashes(folder)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.repo.resolve(), args.output.resolve())
