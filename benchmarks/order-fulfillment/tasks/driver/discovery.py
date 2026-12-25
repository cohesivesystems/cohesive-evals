"""Prepare one documentation-only variation and test its literal code against the frozen SDK."""

import argparse
import json
import re
import xml.etree.ElementTree as ET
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


def render_guide(work, manifest):
    """Refresh the existing offline example for a pinned feed, leaving historical checkpoints alone."""
    source = (work / GUIDE.name).read_text()
    xml = snippet(source, "xml")
    references = ET.fromstring(f"<ItemGroup>{xml}</ItemGroup>")
    names = {item.attrib["Include"] for item in references}
    if names != {"Cohesive.Transitions.Assurance", "Cohesive.Simulation"} or len(references) != 2:
        raise ValueError("Unexpected verification packages")
    version = manifest["packageVersion"]
    expected = {p["file"]: p["sha256"] for p in manifest["packages"]}
    for name in names:
        package = work / "packages" / f"{name}.{version}.nupkg"
        if sha(package) != expected[package.name]:
            raise ValueError(f"Wrong verification package for {name}")
    updated, count = re.subn(r'Version="\[[^"]+\]"', f'Version="[{version}]"', xml)
    if count != 2:
        raise ValueError("Expected two pinned verification versions")
    intro = """# Cohesive SDK

Use `cohesive capabilities` for the offline index, `cohesive find "goal"` to search,
`cohesive learn TOPIC` for guidance and `cohesive examples` for runnable examples.
Check exact signatures against the application with
`cohesive lookup SYMBOL --lockfile src/Fulfillment.Application/packages.lock.json --manifest /opt/cohesive/dependency-manifest.json`.
An optional package needs a reference and restore.

"""
    text = source.replace(xml, updated).replace("Add these references", "Ensure these references appear once")
    text = text.replace("Replace the placeholder in that project's Program.cs.", "Try this in a disposable copy of the test project.")
    return intro + text.removeprefix(intro)


def with_capabilities(guide, catalog):
    """Insert every CLI card once in alphabetical order, without tailoring it to the task."""
    heading = "# Offline checks with Cohesive"
    cards = catalog.splitlines()
    topics = [line.partition(" ")[0] for line in cards]
    if not topics or not all(topics) or len(set(topics)) != len(cards):
        raise ValueError("Expected distinct SDK topics")
    if guide.count(heading) != 1 or "## SDK capabilities" in guide:
        raise ValueError("Expected one offline example without a capability list")
    block = "## SDK capabilities\n\n" + "".join(f"- {card}\n" for card in sorted(cards))
    return guide.replace(heading, block + "\n" + heading)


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
        # Later checkpoints already reference the verification packages.
        existing = {ref.get("Include"): ref.get("Version") for ref in ET.fromstring(source).iter("PackageReference")}
        xml = snippet(text, "xml")
        needed = {ref.get("Include"): ref.get("Version") for ref in ET.fromstring(f"<ItemGroup>{xml}</ItemGroup>")}
        if existing.keys().isdisjoint(needed):
            project.write_text(source.replace("</ItemGroup>", xml + "</ItemGroup>"))
        elif any(existing.get(name) != version for name, version in needed.items()):
            raise ValueError("Guide disagrees with the existing verification references")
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
