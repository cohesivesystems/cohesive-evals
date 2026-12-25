"""Build production, barrier and deliberately broken hosts from one pinned Git tree."""
import argparse
from pathlib import Path
import shutil
import tarfile
import tempfile

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.runtime import capture, run

HERE = Path(__file__).resolve().parent
PIN = "9e391323bb6d3462145fe2eff553fdd58f137d74"
MODEL = "durable.cohesive"
OVERLAYS = {"probe": "barriers.patch", "mutant": "mutations.patch"}


def runtime_pin(fixture):
    """Use the fixture's committed SDK revision or the original qualification pin."""
    return getattr(fixture, "PIN", PIN)


def verify(folder, fixture=None):
    """Reject stale executables, model, pin or overlay inputs before trusting results."""
    manifest = read_json(folder / "build.json")
    if manifest["runtime"] != runtime_pin(fixture) or manifest["hashes"] != hashes(folder, fixture):
        raise ValueError("Rebuild the pinned qualification binaries")
    return manifest


def hashes(folder, fixture=None):
    """Bind the setup and all host variants to the same deployment and overlays."""
    extra = fixture.hashes(folder) if fixture else {}
    return extra | {f: sha(folder / f) for f in ("production", *OVERLAYS, MODEL, "build.log")} | {
        f: sha(HERE / f) for f in (*OVERLAYS.values(), "prepare.py")
    }


def host_sources(source):
    """Fingerprint the whole generic host, allowing only seed.rs contents to vary."""
    host = source / "rust/examples/fulfillment"
    if host.is_symlink() or not (host / "seed.rs").is_file():
        raise ValueError("Expected the pinned generic fulfillment host")
    files = {}
    for path in host.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"Unexpected link in fulfillment host: {path}")
        if path.is_file() and path != host / "seed.rs":
            files[path.relative_to(host)] = sha(path)
    return files


def prepare(repo, folder, fixture=None):
    """Export committed sources only and apply each evaluator overlay in a temporary tree."""
    folder.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as temp, (folder / "build.log").open("w") as log:
        source = Path(temp)
        archive = source / "sources.tar"
        paths = ("lean", "rust", *getattr(fixture, "archive_paths", ()))
        run("git", "-C", repo, "archive", "-o", archive, runtime_pin(fixture), *paths)
        with tarfile.open(archive) as files:
            files.extractall(source, filter="data")
        lean, rust = source / "lean", source / "rust"
        manifest = dict(runtime=runtime_pin(fixture), sourceArchive=sha(archive), lock=sha(rust / "Cargo.lock"),
                        lean=capture("lake", "env", "lean", "--version", cwd=lean),
                        rust=capture("rustc", "--version", cwd=rust), z3=capture("z3", "--version"))
        def build(cwd, *command):
            """Retain compiler output separately from business observations."""
            run(*command, cwd=cwd, stdout=log, stderr=log, timeout=900)

        original = host_sources(source)
        if fixture:
            fixture.install(source, build)
            if host_sources(source) != original:
                raise ValueError("Expected the pinned generic fulfillment host")
        build(lean, "lake", "build", "Examples.DurableFulfillment")
        target = rust / "target"
        for variant in ("production", *OVERLAYS):
            if variant in OVERLAYS:
                build(source, "git", "apply", "--no-index", HERE / OVERLAYS[variant])
            build(rust, "cargo", "build", "--target-dir", target, "--locked", "--features",
                  "databases", "--example", "fulfillment", "--bin", "cohesive")
            shutil.copy2(target / "debug/examples/fulfillment", folder / variant)
            if variant == "production":
                cli = target / "debug/cohesive"
                build(lean, cli, "deployment", "Examples/DurableFulfillment.lean", folder / MODEL)
                manifest["compiler"] = sha(cli)
                if fixture:
                    fixture.project(source, folder, cli, build)
                    if host_sources(source) != original:
                        raise ValueError("Expected the pinned generic fulfillment host")
        log.flush()
        dump(folder / "build.json", dict(manifest, hashes=hashes(folder, fixture)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.repo.resolve(), args.output.resolve())
