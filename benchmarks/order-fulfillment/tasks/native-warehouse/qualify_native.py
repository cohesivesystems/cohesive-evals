"""Build trusted Cohesive warehouse references and grade each stage in isolated stores."""
import argparse
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
TASKS = HERE.parent
SDK = "a92ac2895417580950a3ab68075b649c8f1f7718"
ARCHIVE = TASKS / "historical/evidence/cohesive"
sys.path[:0] = [str(TASKS / path) for path in ("driver", "ranked", "remainder", "historical")]
from grade_release import DOTNET, DLL, PROJECT, compiled_host
from author_database import carried_database
from cohesive_evals.evidence import read_json, dump, sha
from qualify import WrongObservation
from warehouse_search import IMAGE, warehouse_search


def patch(root, path):
    """Apply an archived overlay outside the working checkout or fail before grading."""
    subprocess.run(["git", "apply", "--no-index", path], cwd=root, check=True)


def reconstruct(output):
    """Rebuild the exact C# parent using archived lifecycle, remainder and ranked edits."""
    base = output / "base"
    subprocess.run([sys.executable, TASKS / "build.py", base, "--partial-release"], check=True)
    host = base / "cohesive"
    patch(host, TASKS / "remainder/repairs/cohesive.patch")
    app = host / PROJECT
    shutil.copy(TASKS / "ranked/repairs/PickList.cs", app)
    program = app / "Program.cs"
    anchor = "HostSetup.Configure(app);"
    program.write_text(program.read_text().replace(anchor, anchor + "\napp.MapPickList();"))
    patch(host, TASKS / "historical/export-query.patch")
    expected = read_json(ARCHIVE / "checkpoint.json")["source"]
    actual = {str(path.relative_to(host)): sha(path) for path in app.glob("*.cs")}
    if actual != {key: value for key, value in expected.items() if key.endswith(".cs")}:
        raise ValueError("Historical C# input drift")
    return app


def prepare(sdk, output, task):
    """Use the pinned SDK source and stage only changes appropriate to this depth."""
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=sdk, text=True).strip()
    changes = subprocess.check_output(["git", "status", "--porcelain"], cwd=sdk)
    if revision != SDK or changes:
        raise ValueError(f"Expected a clean Cohesive checkout at {SDK}")
    app = output / "app"
    if task == "historical":
        parent = reconstruct(output)
        app.mkdir()
        for path in parent.glob("*.cs"):
            shutil.copy(path, app)
        shutil.copy(HERE / "Fulfillment.Application.csproj", app)
        patch(app, HERE / "historical.patch")
        for name in ("HistoryImport.cs", "TicketCommands.cs"):
            shutil.copy(HERE / name, app)
        return ARCHIVE
    parent = output.parent / "historical"
    prior = read_json(parent / "report.json")
    if prior["kind"] != "passed" or prior["sdk"] != SDK or sources(parent / "app") != prior["source"]:
        raise ValueError("Expected the unchanged qualified import host")
    if prior["databaseSha256"] != read_json(parent / "checkpoint.json")["databaseSha256"]:
        raise ValueError("Import database differs from its qualified report")
    shutil.copytree(parent / "app", app, ignore=shutil.ignore_patterns("bin", "obj"))
    patch(app, HERE / "search.patch")
    shutil.copy(HERE / "Publication.cs", app)
    return parent


def sources(app):
    """Identify application inputs independently of intermediate build outputs."""
    return {p.name: sha(p) for p in sorted(app.iterdir()) if p.is_file()}


def grade(task, output, archive, result):
    """Restore fresh copies for the public grader and the independent commit interruption."""
    # Each CLI invocation imports only one task's legacy verify module.
    sys.path.insert(0, str(TASKS / task))
    import verify
    if task == "historical":
        import commit_fault as fault
    else:
        import probe as fault
        result.update(searchImage=IMAGE, bridge=sha(HERE / "bridge.sql"))
    runtime = replace(DOTNET, build=("test", "-f", DLL))
    digest = read_json(archive / "checkpoint.json")["databaseSha256"]
    result["inputDatabaseSha256"] = digest
    with compiled_host(output / "deploy", runtime=runtime) as (host, check):
        check.check_returncode()
        for case, run in (("live", verify.exercise), ("fault", fault.exercise)):
            result["case"] = case
            search = warehouse_search(host) if task == "search-cutover" else nullcontext()
            save = output / "database.dump" if task == "historical" and case == "live" else None
            with carried_database(host, archive / "database.dump", digest, save) as db, search:
                if task == "search-cutover":
                    verify.sql(db, (HERE / "bridge.sql").read_text())
                observation = run(host, db)
                if "historyPage" in observation:
                    observation["historyPageRows"] = len(observation.pop("historyPage"))
                result[case] = observation
                print(task, case, observation, flush=True)
    if task == "historical":
        result["databaseSha256"] = sha(output / "database.dump")
        dump(output / "checkpoint.json", {"databaseSha256": result["databaseSha256"]})
    result.pop("case")


def main():
    """Record build and setup failures separately from failed product assertions."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("historical", "search-cutover"))
    parser.add_argument("sdk", type=Path)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    output = args.root.resolve() / args.task
    output.mkdir(parents=True)
    result = dict(task=args.task, sdk=SDK, kind="setup")
    try:
        sdk = args.sdk.resolve()
        archive = prepare(sdk, output, args.task)
        app = output / "app"
        result.update(kind="build", source=sources(app))
        # Publish trusted framework-dependent IL. The unchanged runtime runs it without networking.
        subprocess.run(["dotnet", "publish", app, "-c", "Release", "--no-self-contained",
                        "-p:UseAppHost=false", "-p:NuGetAudit=false", f"-p:CohesiveRoot={sdk}",
                        "-o", output / "deploy" / Path(DLL).parent], check=True)
        result.update(kind="setup", binary=sha(output / "deploy" / DLL))
        grade(args.task, output, archive, result)
        result["kind"] = "passed"
    except WrongObservation as error:
        result.update(error.result)
    except AssertionError as error:
        result.update(kind="setup", detail=str(error))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        result["detail"] = str(error)
    dump(output / "report.json", result)
    print(result["kind"], result.get("detail", result.get("assertion", "")))
    return 0 if result["kind"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
