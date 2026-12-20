"""Measure single-root edits on fresh paired PostgreSQL and MongoDB fixtures."""
import argparse
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from qualify import pilot, verification_run
from cohesive_evals.evidence import sha
from cohesive_evals.runtime import capture, run


def build(folder, sdk):
    """Build both references together, changing only symbol visibility and class names."""
    folder.mkdir()
    for path in (HERE / "Delta.csproj", HERE / "Program.cs", HERE.parent / "Contract.cs",
                 HERE.parent / "scorer/Schema.cs"):
        shutil.copy(path, folder)
    references = HERE.parent / "references"
    conventional = (references / "Conventional.cs").read_text()
    (folder / "Conventional.cs").write_text(conventional.replace("class Search", "class Conventional")
                                            .replace("public Search(", "public Conventional("))
    cohesive = (references / "Cohesive.cs").read_text()
    (folder / "Cohesive.cs").write_text(cohesive.replace("static RootedRelation<Document> Build()",
                                                        "public static RootedRelation<Document> Build()"))
    inputs = {p.name: sha(p) for p in folder.iterdir()}
    run("dotnet", "build", str(folder), "-c", "Release", f"-p:SdkRoot={sdk}",
        "-p:NuGetAudit=false", timeout=300)
    return inputs


def measure(output, sdk, flat, samples):
    """Rotate process order and verify each published document before recording results."""
    arms = ["conventional", "adapter", "fresh", "retained", "flat"]
    with verification_run(output, "load-delta", pilot.VerdictError) as session:
        session.condition = "build"
        folder = output / "bench"
        inputs = build(folder, sdk)
        control = output / "flat"
        if build(control, flat) != inputs:
            raise ValueError("Mismatched driver inputs")
        runs = []
        with pilot.mongo(session) as (mongo, image):
            for turn in range(1 if samples == 2 else len(arms)):
                for size in ([2, 96] if turn % 2 == 0 else [96, 2]):
                    for arm in arms[turn:] + arms[:turn]:
                        db = session.condition = f"{arm}_{turn}_{size}"
                        capture("docker", "exec", session.container, "createdb", "-U", "postgres", db)
                        binary = control if arm == "flat" else folder
                        result = run("dotnet", str(binary / "bin/Release/net10.0/Delta.dll"),
                                     session.port, mongo, db, arm, str(size), str(samples),
                                     text=True, stdout=-1)
                        rows = json.loads(result.stdout)
                        if isinstance(rows, dict) and "failure" in rows:
                            raise pilot.VerdictError(db, rows["failure"])
                        if len(rows) != samples * 3:
                            raise ValueError(f"Truncated run {db}")
                        runs.append(dict(turn=turn, size=size, arm=arm, rows=rows))
                        print(db, flush=True)
        session.report(dict(sdk=capture("git", "-C", str(sdk), "rev-parse", "HEAD"),
                            flat=capture("git", "-C", str(flat), "rev-parse", "HEAD"),
                            mongoImage=image, dotnet=capture("dotnet", "--version"),
                            inputs=inputs, driver=sha(Path(__file__)), runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("flat", type=Path)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve(), args.flat.resolve(), 2 if args.smoke else 48)
