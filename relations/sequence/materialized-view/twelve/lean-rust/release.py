"""Compile the qualified SDK archive and the resident timing worker in release mode."""
import argparse
from pathlib import Path
import shutil
import tarfile

from cohesive_evals.evidence import dump, sha
from cohesive_evals.runtime import run
from run import HERE, checked


def prepare(sdk, output):
    """Keep the qualification build intact and record both release executable hashes."""
    build = checked(sdk)
    output.mkdir(parents=True)
    with tarfile.open(sdk / "sdk.tar") as archive:
        archive.extractall(output, filter="data")
    rust = output / "rust"
    shutil.copy(HERE / "resident.rs", rust / "examples")
    run("cargo", "build", "--locked", "--release", "--features", "mongodb",
        "--bin", "cohesive-runtime", "--example", "resident", cwd=rust, timeout=900)
    release = rust / "target/release"
    dump(output / "release.json", dict(qualification=build, worker=sha(HERE / "resident.rs"),
                                      resident=sha(release / "examples/resident"),
                                      cli=sha(release / "cohesive-runtime")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.sdk.resolve(), args.output.resolve())
