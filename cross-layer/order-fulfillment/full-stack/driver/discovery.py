"""Prepare one documentation-only variation and test its literal code against the frozen SDK."""

import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from author_environment import TESTS
from cohesive_evals.evidence import dump, sha
from environment_report import ROOT, expected_dispatch
from grade_release import command, compiled_host
from isolation import inspect_inputs
from participant import files

GUIDE = Path(__file__).with_name("COHESIVE-EXAMPLE.md")
ARMS = ("cohesive", "cohesive-mcp")
STAGES = ("remainder", "ranked")


def snippet(text, language):
    """Extract the single fenced block of the requested language, rejecting ambiguous guides."""
    marker = "```" + language + "\n"
    if text.count(marker) != 1:
        raise ValueError(f"Expected one {language} example")
    block, end, _ = text.split(marker)[1].partition("\n```")
    if not end:
        raise ValueError(f"Unclosed {language} block")
    return block + "\n"


def check(work, image, guide=GUIDE):
    """Compile and run both snippets in a disposable offline copy. Never warm an author's cache."""
    text = guide.read_text()
    with TemporaryDirectory() as tmp:
        copy = Path(tmp).resolve() / "work"
        shutil.copytree(work, copy)
        project = copy / TESTS / "Fulfillment.Tests.csproj"
        source = project.read_text()
        if source.count("</ItemGroup>") != 1:
            raise ValueError("Unexpected starter project")
        project.write_text(source.replace("</ItemGroup>", snippet(text, "xml") + "</ItemGroup>"))
        (project.parent / "Program.cs").write_text(snippet(text, "csharp"))
        with compiled_host(copy, image=image) as (host, build):
            build.check_returncode()
            command(host, "dotnet", "restore", str(TESTS))
            command(host, "dotnet", "restore", str(TESTS), "--locked-mode")
            run = command(host, "dotnet", "run", "--project", str(TESTS), "--no-restore")
            if run.stdout.strip() != "Offline checks passed.":
                raise ValueError("Unexpected example output")
            return run.stdout.strip()


def prepare(source, destination):
    """Copy only verified parent inputs. Update the guide arm's manifest without editing the prompt."""
    environment = json.loads((ROOT / "environment.json").read_bytes())
    destination.mkdir(parents=True, exist_ok=False)
    results = {}
    for stage in STAGES:
        before = source / stage
        target = destination / stage
        target.mkdir()
        if (before / "task.md").read_bytes() != (GUIDE.parent.parent / stage / "task.md").read_bytes():
            raise ValueError(f"Task drift at {stage}")
        shutil.copyfile(before / "task.md", target / "task.md")
        for arm in ARMS:
            expected = expected_dispatch(stage, arm, environment)
            original = before / "evidence" / arm
            seed = target / "evidence" / arm
            seed.mkdir(parents=True)
            if sha(original / "checkpoint.json") != environment["stages"][stage][arm]["checkpoint"]:
                raise ValueError(f"Checkpoint drift at {stage}/{arm}")
            checkpoint = json.loads((original / "checkpoint.json").read_bytes())
            if sha(original / "database.dump") != expected["databaseSha256"]:
                raise ValueError(f"Wrong archive at {stage}/{arm}")
            shutil.copyfile(original / "database.dump", seed / "database.dump")
            work = target / arm / "work"
            shutil.copytree(before / arm / "work", work, symlinks=True)
            if any(p.is_symlink() for p in work.rglob("*")) or files(work) != expected["source"]:
                raise ValueError(f"Wrong application at {stage}/{arm}")
            shutil.copyfile(GUIDE, work / GUIDE.name)
            checkpoint["source"][GUIDE.name] = sha(GUIDE)
            checkpoint["isolation"] = inspect_inputs(work.parent, "work", checkpoint["source"], image=environment["image"])
            dump(seed / "checkpoint.json", checkpoint)
        # Both arms have the same source and image. Run once per distinct application.
        results[stage] = check(target / "cohesive/work", environment["image"])
        print(stage, results[stage], flush=True)
    dump(destination / "example.json", dict(guide=sha(GUIDE), parent=sha(ROOT / "environment.json"),
                                            checks=results))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    prepare(args.source.resolve(), args.destination.resolve())
