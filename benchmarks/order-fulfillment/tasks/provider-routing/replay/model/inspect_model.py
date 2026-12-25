"""Probe the registered reservation effect on a disposable copy of the qualified SDK replay."""

import argparse
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import qualify_routing as p1
from grade_release import DLL


def check(reference):
    """Verify source identity before exposing the same effect for a disconnected .NET run."""
    original = p1.read_json(HERE.parent / "results.json")
    if p1.files(reference / p1.PROJECT) != original["application"]:
        raise ValueError("Expected the qualified Cohesive application")
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory) / "probe"
        shutil.copytree(reference, work)
        app = work / p1.PROJECT
        anchor = "        services.AddSingleton(p => bindings.Bind"
        p1.replace(app / "PartnerReservations.cs", anchor, "        services.AddSingleton(reserve);\n" + anchor)
        shutil.copyfile(HERE / "Inspect.cs", app / "Program.cs")
        with p1.v1.compiled_host(work) as (host, build):
            if build.returncode:
                raise RuntimeError("Probe build failed: " + build.stdout[-3000:] + build.stderr[-500:])
            result = p1.v1.command(host, "dotnet", DLL)
            for provider in ("North", "South"):
                if provider + " passed" not in result.stdout.splitlines():
                    raise RuntimeError("Missing probe result for " + provider)
            print(result.stdout.strip())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    check(parser.parse_args().reference.resolve())
