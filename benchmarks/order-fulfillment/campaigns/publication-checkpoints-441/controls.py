"""Stage two identical #429 Bash environments and qualify opt-in source navigation."""
import asyncio
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "publication-navigation-429"
sys.path.insert(0, str(BASE))
from qualify_navigation import prior, execute, read_json, record, sha

sys.path.insert(0, str(HERE.parent / "publication-runtime-386"))
from preflight import check, verify, compiled_host, carried_database, DOTNET
import performance_tools

ARMS = {name: (name, prior.CS) for name in ("standard", "indexed")}
COMMON = "The author shell supports Bash and rg."
CUE = "Use cohesive navigate --query TEXT or MCP navigate to locate starter routes, handlers, relations and publication bindings."


def stage(root, archive, name):
    """Keep the original task, app and test harness, replacing the static guide with a tool condition."""
    source = archive / "guided"
    old = read_json(BASE / "pins.json")
    prompt = archive / "standard/prompt.txt"
    if sha(prompt) != old["conditions"]["standard"]["prompt"]:
        raise ValueError("Unrecognized previous prompt")
    folder = root / name
    folder.mkdir()
    for key in ("trees", "control", "stages"):
        shutil.copytree(source / key, folder / key)
    for key in ("inspection.json", "packages.json", "reference.json"):
        shutil.copyfile(source / key, folder / key)
    shutil.copytree(root / "tools", folder / "tools")
    if name == "indexed":
        app = folder / "trees" / prior.CS / "work/src/Fulfillment.Application"
        for tool in (folder / "tools").iterdir():
            target = tool / "application-source"
            target.mkdir()
            for file in app.glob("*.cs"):
                shutil.copyfile(file, target / file.name)
    path = folder / "stages" / prior.CS
    original = (archive / "standard/stages" / prior.CS / "task.md").read_text()
    if not prompt.read_text().startswith(original):
        raise ValueError("Unexpected task framing")
    task = original + "\n" + COMMON + (" " + CUE if name == "indexed" else "") + "\n"
    (path / "task.md").write_text(task)
    (folder / "prompt.txt").write_text(task + prompt.read_text()[len(original):])
    checkpoint = path / "evidence" / prior.CS / "checkpoint.json"
    record(checkpoint, dict(read_json(checkpoint), retainPublicationPasses=True))


def validate(pages):
    """Require known warehouse endpoints and dependencies from the reviewed starter."""
    routes = pages["PUT /v2/picking"]["items"]
    expected = {"PUT /v2/picking-lines/{id}", "PUT /v2/picking-stock/{id}/{sku}"}
    if {r["symbol"] for r in routes} != expected or any("Run@Quantities.cs:20" not in r["dependencies"] for r in routes):
        raise ValueError("Incorrect forwarded routes")
    if len({p["snapshot"] for p in pages.values()}) != 1:
        raise ValueError("Source snapshot drift")
    items = pages["publication"]["items"] + pages["Eligible"]["items"]
    if not {"warehouse/picks", "Eligible", "Publication.WatchMappedThrough", "AddHostedService"} <= {x["symbol"] for x in items}:
        raise ValueError("Incomplete publication path")
    if not any(x["symbol"] == "warehouse/picks" and "Eligible@PickList.cs:17" in x["dependencies"] for x in items):
        raise ValueError("Missing relation dependency")


def qualify(folder, indexed):
    """Verify both transports and run the control with the same test command."""
    work = folder / "trees" / prior.CS / "work"
    asyncio.run(check(folder, work=work, examples=["ElasticPublicationFixture", "CaptureContext"],
                      database=True, compact=True, navigation=indexed))
    parity = read_json(folder / "parity.json")
    if indexed:
        validate(parity["navigation"])
    parent = folder / "stages" / prior.CS / "evidence" / prior.CS
    with compiled_host(work, runtime=DOTNET) as (host, build):
        build.check_returncode()
        with carried_database(host, parent / "database.dump", read_json(parent / "checkpoint.json")["databaseSha256"],
                              vacuum_analyze=True) as db:
            parity["live"] = asyncio.run(verify(folder, work, host, db, performance_tools,
                                                compact=True, cloning=True, navigation=indexed))
    record(folder / "parity.json", parity)
    result = execute(folder, folder / "control", True)
    result.check_returncode()
    print(folder.name, result.stdout, flush=True)
    record(folder / "qualified.json", dict(outcome=result.stdout.strip()))


if __name__ == "__main__":
    root, archive = map(Path, sys.argv[1:])
    for name in ARMS:
        folder = root / name
        if not folder.exists():
            stage(root, archive, name)
        if not (folder / "qualified.json").exists():
            qualify(folder, name == "indexed")
