"""Freeze Load Search author inputs and check qualified solutions offline without model calls."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import author
import author_session
from budget import CALIBRATION
import campaign
import claude_author
from cohesive_evals.evidence import dump, read_json, sha
from participant import SDK, files

HERE = Path(__file__).resolve().parent.parent
# The qualification module imports its sibling mutation definitions by bare name.
sys.path.append(str(HERE))
from evolution.qualify import ARMS, SDK as REVISION, stage_source

MODELS = {"gpt": author_session.MODEL, "claude": claude_author.MODEL}
STAGES = range(8, 15)


def controller_hashes():
    """Identify the actual offline controllers and dispatch helper used by this cohort."""
    driver = Path(author_session.__file__).parent
    names = ("author_session", "agent_calibration", "participant", "budget", "claude_author",
             "claude_shell", "shell_activity")
    return {"author": sha(Path(author.__file__)), **{name: sha(driver / f"{name}.py") for name in names}}


def schedule():
    """Pair by stage and model, alternating arm order and sharing the first attempt."""
    for stage in STAGES:
        modes = ["shared"] if stage == 8 else ["independent", "cumulative"]
        for index, provider in enumerate(MODELS):
            for offset, mode in enumerate(modes):
                order = ARMS if (stage + index + offset) % 2 == 0 else reversed(ARMS)
                for arm in order:
                    name = f"{provider}-{arm}-{mode}-{stage}"
                    prior = None
                    if mode == "cumulative":
                        previous = "shared" if stage == 9 else "cumulative"
                        prior = f"{provider}-{arm}-{previous}-{stage - 1}"
                    yield dict(name=name, provider=provider, arm=arm, stage=stage, previous=prior)


def request(arm, stage):
    """Expose only the cumulative business changes and applicable stack requirements."""
    if arm not in ARMS or stage not in STAGES:
        raise ValueError("Unknown author checkpoint")
    base = author.packet(arm, 7).replace("Extend the supplied stage 6 solution", "Use the stage 7 interface")
    base = base.replace("The packages include XML documentation.",
                        "SDK assemblies and XML docs are in /feed/lib. See SDK.md for a relationship example. "
                        "Keep the supplied dependency storage layout.")
    rules = (HERE / "requirements.md").read_text().split("\n## ")[1:]
    changes = "\n## ".join(rules[:stage - 6])
    if not changes.split("\n## ")[-1].startswith(f"{stage} · "):
        raise ValueError("Unexpected requirement ordering")
    return (f"Implement stage {stage}. Keep all prior behavior except explicit replacements. "
            "Use the current Contract.cs and SchemaChanges.cs. Each stage starts with fresh stores. "
            "The supplied Search.cs may need repairs.\n\n" + base + "\n## " + changes.strip() + "\n")


def verified(matrix, cases, arm, stage):
    """Locate one qualified source, refusing edited or incomplete checkpoints."""
    key = arm.lower() + str(stage)
    path = matrix / key / "references" / f"{arm}.cs"
    if sha(path) != cases[key]["source"] or not cases[key]["reopened"]:
        raise ValueError(f"Unqualified source for {key}")
    return path


def template(root, matrix, arm):
    """Reuse the locked .NET application project and copy only SDK binaries and documentation."""
    folder = root / arm
    work, feed = author.prepare(folder, "Conventional", 7, package_only=True)
    if arm == "Cohesive":
        library = feed / "lib"
        library.mkdir()
        binaries = matrix / "cohesive14/bin/Release/net10.0"
        for pattern in ("Cohesive*.dll", "Cohesive*.xml", "Microsoft.Extensions.*.dll"):
            for path in binaries.glob(pattern):
                if ".Testing." in path.name:
                    raise ValueError("Test dependency in SDK feed")
                shutil.copyfile(path, library / path.name)
        campaign.references(work / "Search.csproj")
        guide = matrix / REVISION / "src/adapters/Cohesive.Adapters.Postgres/README.md"
        heading = "### Deriving a read plan from rooted relationships"
        example = guide.read_text().split(heading, 1)[1].split("\n##", 1)[0]
        (work / "SDK.md").write_text(heading + example)
    return work, feed


def check(work, feed, solution):
    """Build the clean solution in a disposable copy. Never mount answers in an author session."""
    with TemporaryDirectory() as temp:
        copy = Path(temp) / "work"
        shutil.copytree(work, copy)
        shutil.copyfile(solution, copy / "Search.cs")
        subprocess.run(["docker", "run", "--rm", "--network", "none", "--cap-drop", "ALL",
                        "--security-opt", "no-new-privileges", "--user", "1654:1654",
                        "-v", f"{copy}:/work", "-v", f"{feed}:/feed:ro", "-w", "/work",
                        SDK, "dotnet", "build", "--nologo", "-v:q"], check=True)


def freeze(root, matrix):
    """Verify the qualification, build all offline projects and write hashes only after success."""
    report = read_json(HERE / "qualified.json")
    if not report["passed"] or report != read_json(matrix / "report.json"):
        raise ValueError("Use the archived qualification run")
    cases = report["conditions"]["cases"]
    root.mkdir(parents=True, exist_ok=False)
    manifest = dict(sdk=REVISION, image=SDK, models=MODELS, seconds=author_session.SECONDS,
                    tokens=CALIBRATION.limit, controllers=controller_hashes(),
                    execServer="9d81b598ee3747c960ecb3f249deeae1379fad0a5bd8700a83c5558bd3b72195",
                    schedule=list(schedule()), feeds={}, packets={})
    for arm in ARMS:
        template_work, feed = template(root, matrix, arm)
        manifest["feeds"][arm] = files(feed)
        for stage in STAGES:
            name = arm + str(stage)
            packet = root / name
            work = packet / "work"
            shutil.copytree(template_work, work)
            shutil.copyfile(verified(matrix, cases, arm, stage - 1), work / "Search.cs")
            for item in ("Contract.cs", "SchemaChanges.cs"):
                (work / item).write_text(stage_source(HERE / item, stage))
            if sha(work / "Contract.cs") != cases[name.lower()]["contract"]:
                raise ValueError(f"Contract mismatch for {name}")
            prompt = request(arm, stage)
            (packet / "request.md").write_text(prompt)
            (packet / "prompt.md").write_text(CALIBRATION.prompt(prompt))
            check(work, feed, verified(matrix, cases, arm, stage))
            manifest["packets"][name] = files(packet)
            print(name, "verified", flush=True)
        shutil.rmtree(template_work)
        (root / arm / "initial.cs").unlink()
    dump(root / "manifest.json", manifest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("qualification", type=Path)
    args = parser.parse_args()
    freeze(args.output.resolve(), args.qualification.resolve())
