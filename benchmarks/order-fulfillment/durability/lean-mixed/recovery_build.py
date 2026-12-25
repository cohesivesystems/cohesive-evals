"""Project both split deployments alongside the unchanged PostgreSQL recovery fixture."""
import argparse
from importlib import import_module
from pathlib import Path
import shutil

from cohesive_evals.evidence import sha
from mixed_build import EXTRA_PATHS, TRANSPORT

prepare = import_module("benchmarks.order-fulfillment.durability.lean-rust.prepare")

PIN = "19a92b20dbfd63fbf91b9f2e7085fb84f45ce830"
MODELS = ("DurableMixed", "Mixed")


class Fixture:
    """Use the same binaries, overlay inputs and gateway for all three deployments."""

    PIN = PIN
    archive_paths = EXTRA_PATHS

    def install(self, source, build):
        """Elaborate both committed SDK examples before applying any host overlays."""
        build(source / "lean", "lake", "build", *("Examples." + name for name in MODELS))

    def project(self, source, folder, cli, build):
        """Use the production exporter and copy the pinned emulator transport."""
        for name in MODELS:
            build(source / "lean", cli, "deployment", f"Examples/{name}.lean", folder / f"{name}.cohesive")
        for name in TRANSPORT:
            dest = folder / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / name, dest)

    def hashes(self, folder):
        """Reject drift in either application, transport, or fixture source."""
        files = [*TRANSPORT, *(name + ".cohesive" for name in MODELS)]
        return {name: sha(folder / name) for name in files} | {
            name: sha(Path(__file__).with_name(name)) for name in ("recovery_build.py", "mixed_build.py")
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    repo = args.repo.resolve()
    prepare.prepare(repo, args.output.resolve(), Fixture())
