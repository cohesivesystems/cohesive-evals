"""Rehearse three TypeScript grant implementations against the carried .NET order."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from author_database import POSTGRES_ENV, carried_database, seed_for
from grade_release import Runtime, compiled_host, exercise

NODE = Runtime(
    ("node_modules/.bin/tsc",),
    ("node", "dist/server.js"),
    prepare=("ln", "-s", "/opt/preview/node_modules", "node_modules"),
)
SOURCE = Path(__file__).resolve().parent / "preview"


def rehearse(work, image, stack):
    """Compile offline and grade one stack using its own disposable database."""
    with compiled_host(work, image=image, runtime=NODE, environment={**POSTGRES_ENV, "STACK": stack}) as (name, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-2400:])
        with carried_database(name, *seed_for("conventional")):
            return exercise(name, ["--migrate"], runtime=NODE)


def main():
    """Build the locked dependency image once and save independent outcomes to a new directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=False)
    image = subprocess.check_output(["docker", "build", "-q", str(SOURCE)], text=True).strip()
    failed = False
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory).resolve()
        for pattern in ("*.ts", "*.json"):
            for source in SOURCE.glob(pattern):
                shutil.copyfile(source, work / source.name)
        for stack in ("conventional", "effect", "alchemy"):
            try:
                result = rehearse(work, image, stack)
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                result = dict(kind="setup", detail=str(error))
            result.update(stack=stack, image=image, seed=seed_for("conventional")[1])
            (output / f"{stack}.json").write_text(json.dumps(result, indent=2) + "\n")
            print(stack, result["kind"], len(result.get("passed", [])), result.get("detail", ""), flush=True)
            failed |= result["kind"] != "passed"
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
