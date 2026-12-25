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


def build(folder, sdk, phases, ordered=False, *, interleaved=False):
    """Build both references together, optionally exposing the worker delivery contract."""
    folder.mkdir()
    for path in (HERE / "Delta.csproj", HERE / ("Interleaved.cs" if interleaved else "Program.cs"), HERE.parent / "Contract.cs",
                 HERE.parent / "scorer/Schema.cs"):
        shutil.copy(path, folder)
    references = HERE.parent / "references"
    conventional = (references / "Conventional.cs").read_text()
    (folder / "Conventional.cs").write_text(conventional.replace("class Search", "class Conventional")
                                            .replace("public Search(", "public Conventional("))
    cohesive = (references / "Cohesive.cs").read_text()
    cohesive = cohesive.replace("readonly PostgresRootedView", "internal readonly PostgresRootedView")
    if interleaved:
        cohesive = cohesive.replace("NpgsqlDataSource operators)",
                                    "NpgsqlDataSource operators, RootedChangeSource changes)")
        cohesive = cohesive.replace(".Table<Carrier>", ".ChangesFrom(changes)\n            .Table<Carrier>")
    (folder / "Cohesive.cs").write_text(cohesive.replace("static RootedRelation<Document> Build()",
                                                        "public static RootedRelation<Document> Build()"))
    inputs = {p.name: sha(p) for p in folder.iterdir()}
    run("dotnet", "build", str(folder), "-c", "Release", f"-p:SdkRoot={sdk}",
        "-m:1", "-nr:false", "-p:NuGetAudit=false", f"-p:TimeStages={str(phases).lower()}",
        f"-p:OrderedDelivery={str(ordered).lower()}", timeout=300)
    return inputs


def measure(output, sdk, flat, samples, phases, ordered):
    """Rotate process order and verify each published document before recording results."""
    arms = ["conventional", "adapter", "fresh", "retained", "flat"]
    if ordered:
        arms = ["conventional", "adapter", "ordered", "retained", "previous"]
    if phases:
        arms = ["retained", "flat"]
    with verification_run(output, "load-delta", pilot.VerdictError) as session:
        session.condition = "build"
        folder = output / "bench"
        inputs = build(folder, sdk, phases, ordered)
        control = output / "flat"
        if build(control, flat, phases) != inputs:
            raise ValueError("Mismatched driver inputs")
        runs = []
        with pilot.mongo(session) as (mongo, image):
            turns = 6 if phases else len(arms)
            for index in range(1 if samples == 2 else turns):
                turn = index % len(arms)
                for size in ([96] if phases else ([2, 96] if turn % 2 == 0 else [96, 2])):
                    for arm in arms[turn:] + arms[:turn]:
                        db = session.condition = f"{arm}_{index}_{size}"
                        capture("docker", "exec", session.container, "createdb", "-U", "postgres", db)
                        binary = control if arm in ("flat", "previous") else folder
                        result = run("dotnet", str(binary / "bin/Release/net10.0/Delta.dll"),
                                     session.port, mongo, db, arm, str(size), str(samples),
                                     text=True, stdout=-1)
                        rows = json.loads(result.stdout)
                        if isinstance(rows, dict) and "failure" in rows:
                            raise pilot.VerdictError(db, rows["failure"])
                        if len(rows) != samples * 3:
                            raise ValueError(f"Truncated run {db}")
                        runs.append(dict(turn=index, size=size, arm=arm, rows=rows))
                        print(db, flush=True)
        session.report(dict(phases=phases, ordered=ordered, sdk=capture("git", "-C", str(sdk), "rev-parse", "HEAD"),
                            controlSdk=capture("git", "-C", str(flat), "rev-parse", "HEAD"),
                            mongoImage=image, dotnet=capture("dotnet", "--version"),
                            inputs=inputs, driver=sha(Path(__file__)), runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("flat", type=Path)
    parser.add_argument("--smoke", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--phases", action="store_true")
    mode.add_argument("--ordered", action="store_true", help="Use the third argument as prior SDK control")
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve(), args.flat.resolve(), 2 if args.smoke else 48,
            args.phases, args.ordered)
