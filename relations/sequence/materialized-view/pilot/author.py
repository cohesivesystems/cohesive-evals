"""Prepare an independent checkpoint and run one pinned, offline author turn."""
import argparse
import asyncio
import base64
import hashlib
import json
from pathlib import Path
import shutil
import sys
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT.parents[2]))
from cohesive_evals.evidence import dump, sha

STAGES = {"FACILITIES": 2, "CHANGES": 3, "FANOUT": 4, "RECOVERY": 5, "CARRIERS": 6}
ARMS = ("Conventional", "Cohesive")
GUIDE = HERE / "discovery/PostgresRootedView.cs.txt"
ADAPTER = "Cohesive.Adapters.Postgres"
PACKAGE = HERE / "package-only" / f"{ADAPTER}.0.1.0-eval.90f30c6b.nupkg"
STUB = """using MongoDB.Driver;
using Npgsql;

public sealed class Search : ISearch
{
    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities, string name, int size,
        NpgsqlDataSource operators) { }

    public Task InitializeAsync() => throw new NotImplementedException();
    public Task BackfillAsync() => throw new NotImplementedException();
    public Task<Document?> GetAsync(string id) => throw new NotImplementedException();
}
"""


def materialize(path, stage):
    """Strip inactive and future text from these simple nested C# stage directives."""
    active = [True]
    lines = []
    for line in path.read_text().splitlines(keepends=True):
        if line.startswith("#if "):
            active.append(stage >= STAGES[line[4:].strip()])
        elif line.startswith("#else"):
            active[-1] = not active[-1]
        elif line.startswith("#endif"):
            active.pop()
        elif line.startswith("#"):
            raise ValueError(line)
        elif all(active) and not (stage < 6 and line.startswith("public sealed record Carrier(")):
            lines.append(line)
    if active != [True]:
        raise ValueError("Unbalanced reference directives")
    return "".join(lines)


def packet(arm, stage):
    """Give each arm the same cumulative task and its required observer interface."""
    tasks = (HERE / "tasks.md").read_text().split("\n## ")
    if stage == 7:
        tasks.append((ROOT / "twelve/task.md").read_text().split("## ", 1)[1])
    stack = (HERE / "stack.md").read_text().split("\n---\n")[ARMS.index(arm)]
    return "\n## ".join(tasks[:stage + 1]) + "\n" + stack


def application_lock(arm, package_only):
    """Pin the author feed without the private scorer dependency."""
    lock = json.loads((ROOT / "locks" / f"{arm}.json").read_text())
    lock["dependencies"]["net10.0"].pop("Cohesive.Adapters.Postgres.Testing", None)
    if package_only and arm == "Cohesive":
        # Only the documentation changes. Update the isolated feed's NuGet integrity pin.
        digest = hashlib.sha512(PACKAGE.read_bytes()).digest()
        lock["dependencies"]["net10.0"][ADAPTER]["contentHash"] = base64.b64encode(digest).decode()
    return lock


def prepare(folder, arm, stage, *, quickstart=False, package_only=False):
    """Stage only the previous solution, current contract and locked application packages."""
    if stage == 7 and not package_only:
        raise ValueError("Use --package-only for the twelve-input extension")
    if (quickstart or package_only) and stage not in (1, 2, 7):
        raise ValueError("The discovery follow-up covers stages 1 and 2")
    work = folder / "work"
    feed = folder / "feed"
    work.mkdir(parents=True)
    feed.mkdir()
    start = STUB if stage == 1 else materialize(ROOT / "references" / f"{arm}.cs", stage - 1)
    (folder / "initial.cs").write_text(start)
    (work / "Search.cs").write_text(start)
    contract = ROOT / ("twelve/Contract.cs" if stage == 7 else "Contract.cs")
    (work / "Contract.cs").write_text(materialize(contract, stage))
    project = ET.parse(ROOT / "LoadSearch.csproj")
    group = project.find("PropertyGroup")
    for item in list(group):
        if item.tag not in ("TargetFramework", "ImplicitUsings", "Nullable"):
            group.remove(item)
    packages = project.find("ItemGroup")
    for item in list(packages):
        if item.tag != "PackageReference" or item.get("Include").endswith(".Testing") or (
                arm == "Conventional" and item.get("Condition")):
            packages.remove(item)
        else:
            item.attrib.pop("Condition", None)
    ET.SubElement(group, "RestoreSources").text = "/feed"
    ET.SubElement(group, "NuGetAudit").text = "false"
    ET.SubElement(group, "RestoreLockedMode").text = "true"
    project.write(work / "Search.csproj")
    lock = application_lock(arm, package_only)
    dump(work / "packages.lock.json", lock)
    from participant import stage_packages
    stage_packages(work / "packages.lock.json", ROOT / "sdk", Path.home() / ".nuget/packages", feed)
    if package_only and arm == "Cohesive":
        shutil.copyfile(PACKAGE, feed / PACKAGE.name)
    elif quickstart and arm == "Cohesive":
        shutil.copyfile(GUIDE, work / GUIDE.name)
    return work, feed


async def run(args):
    """Use the frozen fulfillment pilot controllers with the same uncached-token meter."""
    from participant import SDK, files

    folder = args.folder.resolve()
    work, feed = prepare(folder, args.arm, args.stage, quickstart=args.quickstart,
                         package_only=args.package_only)
    await dispatch(args, work, packet(args.arm, args.stage), SDK, ["-v", f"{feed}:/feed:ro"],
                   {**files(work), **files(feed)}, "Search.cs")


async def dispatch(args, work, request, image, mounts, inputs, filename):
    """Run the isolated controller and freeze only the declared submission after a valid stop."""
    import agent_calibration
    import author_session
    import claude_author
    from budget import CALIBRATION

    folder = args.folder.resolve()
    claude = args.provider == "claude"
    controller = claude_author.controller if claude else agent_calibration.controller
    model = claude_author.MODEL if claude else author_session.MODEL
    prompt = CALIBRATION.prompt(request)
    dump(folder / "dispatch.json", dict(stage=args.stage, arm=args.arm, model=model, prompt=prompt,
         image=image, inputs=inputs,
         binary=None if claude else sha(args.binary)))
    async with controller(work, args.binary, model, None, writable=True, image=image,
                          extra_args=mounts) as (app, container, thread, env, _):
        if claude:
            result = await claude_author.run(container, prompt, folder, CALIBRATION, author_session.SECONDS)
        else:
            start = asyncio.get_running_loop().time()
            turn = await agent_calibration.rpc(app, 5, "turn/start", dict(
                threadId=thread, environments=env, sandboxPolicy=dict(type="externalSandbox", networkAccess="restricted"),
                input=[dict(type="text", text=prompt, text_elements=[])]))
            result = await author_session.observe(app, thread, turn["turn"]["id"], folder, start, CALIBRATION)
    dump(folder / "session.json", result)
    if result["stop"] not in ("completed", "wall-budget", "token-budget"):
        raise RuntimeError(result["stop"])
    source = work / filename
    if work.is_symlink() or source.is_symlink() or not source.is_file() or source.stat().st_size > 500_000:
        raise ValueError("Invalid submission")
    shutil.copyfile(source, folder / ("submission" + source.suffix))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("provider", choices=("gpt", "claude"))
    parser.add_argument("arm", choices=ARMS)
    parser.add_argument("stage", type=int, choices=range(1, 8))
    parser.add_argument("--binary", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--package-only", action="store_true", help="Ship the guide only in the NuGet package")
    mode.add_argument("--quickstart", action="store_true", help="Expose the packaged example on Cohesive only")
    asyncio.run(run(parser.parse_args()))
