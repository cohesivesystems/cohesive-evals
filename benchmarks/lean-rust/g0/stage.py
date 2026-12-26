"""Stage the public G0 application and an offline, compiled-only SDK from a frozen build."""

import argparse
import shutil
import subprocess
from pathlib import Path

from cohesive_evals.evidence import dump, sha

SDK = "0a50552db84a353109c9af1c74f34d54c97faafa"
IMAGE = "sha256:ecd66be05a3e72ae8b1671849b31c940ff2a9b16ac80ff626320b29ee9671380"
SOLVER = {
    "bin/z3": "5315c08ab26b870573e273cfa9f92f30320a08f6de3b58ba59d56f36af11f073",
    "lib/aarch64-linux-gnu/libz3.so.4": "ab6047880a8135653710cfeb65df78e3c5e289910ba8ff310f7e82a4d97bec74",
}
# G0 only, in import order. No directory copy of Examples or the eval tree.
MODULES = (
    "Shared/OrderStatus", "Shared/Order", "Shared/InventoryItem", "Shared/Store",
    "Shared/StockEvents", "Shared/Reservation", "Availability", "Benchmark",
    "Shared/LocalInfra", "BenchmarkDeployment",
)
PUBLIC = Path(__file__).resolve().parents[2] / "order-fulfillment/conditions/cohesive"


def inventory(folder):
    """Hash relative paths and bytes, refusing symlinks and special files."""
    if not folder.is_dir() or folder.is_symlink():
        raise ValueError(f"Unexpected package directory {folder}")
    result = {}
    for path in sorted(folder.rglob("*")):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError(f"Unexpected entry {path}")
        if path.is_file():
            result[path.relative_to(folder).as_posix()] = sha(path)
    return result


def stage(repo, private, solver, out):
    """Copy only compiled modules, pinned solver files, and editable public sources."""
    out.mkdir()
    sdk, app = out / "sdk", out / "app"
    lib = private / "lean/.lake/build/lib/lean"
    for path in [lib / "Cohesive.olean", *(lib / "Cohesive").rglob("*.olean")]:
        dest = sdk / path.relative_to(lib)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
    for name, digest in SOLVER.items():
        path = solver / name
        if sha(path) != digest:
            raise ValueError(f"Wrong solver file {name}")
        (sdk / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(path, sdk / name)
    for module in MODULES:
        source = subprocess.check_output(
            ["git", "-C", repo, "show", f"{SDK}:lean/Examples/{module}.lean"], text=True)
        if module == "Benchmark":
            # Stop after the host-local service, before alternate profiles and SDK probes.
            source = source[:source.index("/-- Same business steps")] + "end Benchmark\n"
        dest = app / f"G0/{module}.lean"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(source.replace("import Examples.", "import G0."))
    for name in ("CONTRACT.md", "schemas.json"):
        shutil.copyfile(PUBLIC / name, app / name)
    shutil.copyfile(Path(__file__).with_name("build.sh"), app / "build.sh")
    runtime = out / "cohesive-runtime"
    shutil.copy(private / "rust/target/debug/cohesive-runtime", runtime)
    dump(out / "pin.json", dict(revision=SDK, toolchain=IMAGE, runtime=sha(runtime),
                               modules=inventory(sdk), application=inventory(app)))
    print(sha(out / "pin.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("repo", "private", "solver", "out"):
        parser.add_argument(arg, type=Path)
    stage(**vars(parser.parse_args()))
