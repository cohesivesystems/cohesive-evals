"""Build an isolated compiler or runtime from a committed Cohesive SDK revision."""
import tarfile

from .evidence import sha
from .runtime import capture, run

HOST = "rust/target/debug/cohesive-runtime"
COMPILER = "rust/target/debug/cohesive"


def build_runtime(repo, build, revision, *, compiler=False, features="databases"):
    """Build the requested adapter features from a Git archive and hash the binaries."""
    build.mkdir(parents=True)
    archive = build / "sdk.tar"
    run("git", "-C", repo, "archive", "-o", archive, revision, "lean", "rust")
    with tarfile.open(archive) as source:
        source.extractall(build, filter="data")
    extra = ("--bin", "cohesive") if compiler else ()
    run("cargo", "build", "--locked", "--features", features, "--bin", "cohesive-runtime", *extra,
        cwd=build / "rust", timeout=900)
    info = dict(sdk=revision, archive=sha(archive), host=sha(build / HOST),
                lean=capture("lake", "env", "lean", "--version", cwd=build / "lean"),
                rust=capture("rustc", "--version", cwd=build / "rust"))
    if compiler:
        info["compiler"] = sha(build / COMPILER)
    return info
