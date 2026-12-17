"""Build a trusted SDK archive and two verified Lean deployments for the cancellation probe."""
import argparse
import hashlib
from pathlib import Path
import shutil
import tarfile

from cohesive_evals.evidence import dump, sha
from cohesive_evals.runtime import capture, run

HERE = Path(__file__).resolve().parent
SDK = "1a761913727ccd3c6ded9ebbb94cd76cc77f98d6"
HOST = "rust/target/debug/cohesive-runtime"


def export(build, name):
    """Resolve one schema binding and frame the exact verified bytes for the generic host."""
    lean = build / "lean"
    shutil.copyfile(HERE / f"{name}.lean", lean / "Examples/EvalOrder.lean")
    run("lake", "build", "Examples.EvalOrder", cwd=lean, timeout=600)
    # Examples.Remainder already exports a main. Use #eval to avoid replacing that entry point.
    model = capture("lake", "env", "lean", "-DwarningAsError=true", HERE / "Shipping.lean", cwd=lean)
    digest = hashlib.sha256(model.encode()).hexdigest()
    path = build / f"{name}.cohesive"
    path.write_text('{"sha256":"' + digest + '","model":' + model + '}')
    return sha(path)


def build_from(repo, build, revision=SDK):
    """Compile clean pinned sources without reading another tree's artifacts or working edits."""
    build.mkdir(parents=True)
    archive = build / "sdk.tar"
    run("git", "-C", repo, "archive", "-o", archive, revision, "lean", "rust")
    with tarfile.open(archive) as source:
        source.extractall(build, filter="data")
    run("cargo", "build", "--locked", "--features", "databases", "--bin", "cohesive-runtime",
        cwd=build / "rust", timeout=900)
    return dict(sdk=revision, archive=sha(archive), host=sha(build / HOST),
                lean=capture("lake", "env", "lean", "--version", cwd=build / "lean"),
                rust=capture("rustc", "--version", cwd=build / "rust"),
                models={name: export(build, name) for name in ("Parent", "Candidate")},
                sources={p.name: sha(p) for p in sorted(HERE.glob("*.lean"))})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("build", type=Path)
    args = parser.parse_args()
    dump(args.build / "build.json", build_from(args.repo.resolve(), args.build.resolve()))
