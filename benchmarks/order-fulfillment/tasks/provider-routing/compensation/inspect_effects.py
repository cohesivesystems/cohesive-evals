"""Exercise both registered request effects in a disposable copy of the graded Cohesive reference."""

import argparse
from pathlib import Path
import shutil
import tempfile

from qualify_compensation import HERE, digest, p1
from grade_release import DLL


def inspect(reference, report):
    """Check the application fingerprint and expose only the local effects for offline execution."""
    if report["arm"] != "cohesive" or report["application"] != digest(reference):
        raise ValueError("Expected the qualified Cohesive compensation reference")
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory) / "probe"
        shutil.copytree(reference, work)
        app = work / p1.PROJECT
        anchor = "        services.AddSingleton(p => bindings.Bind"
        expose = "        services.AddSingleton(reserve);\n        services.AddSingleton(release);\n"
        p1.replace(app / "PartnerReservations.cs", anchor, expose + anchor)
        shutil.copyfile(HERE / "Inspect.cs", app / "Program.cs")
        with p1.v1.compiled_host(work) as (host, build):
            if build.returncode:
                raise RuntimeError("Probe build failed: " + build.stdout[-2000:] + build.stderr[-500:])
            result = p1.v1.command(host, "dotnet", DLL)
            for provider in (p1.NORTH, p1.SOUTH):
                if provider + " passed" not in result.stdout.splitlines():
                    raise RuntimeError("Missing probe result for " + provider)
            print(result.stdout.strip())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("graded", type=Path)
    folder = parser.parse_args().graded.resolve()
    inspect(folder / "work", p1.read_json(folder / "results.json"))
