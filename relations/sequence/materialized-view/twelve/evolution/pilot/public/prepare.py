"""Prepare reviewed starters and check the public plans without dispatching any model calls."""
import argparse
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

from cohesive_evals.evidence import dump, read_json, sha
from freeze import HERE, STAGES, check, files, verified


def check_preview(app):
    """Compile a separate consumer against one trusted reference and run its page assertions."""
    binaries = app / "bin/Release/net10.0"
    flags = ET.parse(app / "LoadSearch.csproj").findall(".//DefineConstants")[-1].text
    with TemporaryDirectory() as temp:
        work = Path(temp)
        shutil.copyfile(Path(__file__).with_name("Preview.cs.txt"), work / "Program.cs")
        project = ET.fromstring("""<Project Sdk="Microsoft.NET.Sdk">
            <PropertyGroup><TargetFramework>net10.0</TargetFramework><OutputType>Exe</OutputType>
            <ImplicitUsings>enable</ImplicitUsings><Nullable>enable</Nullable></PropertyGroup>
            <ItemGroup /></Project>""")
        ET.SubElement(project.find("PropertyGroup"), "DefineConstants").text = flags
        ET.SubElement(project.find("ItemGroup"), "Reference", Include=str(binaries / "*.dll"))
        ET.ElementTree(project).write(work / "Preview.csproj")
        subprocess.run(["dotnet", "run", "-c", "Release", "-p:NuGetAudit=false"], cwd=work, check=True)


def prepare(prior, matrix, output):
    """Reuse sealed stage 10 dependencies and prompts. Reject drift before checking solutions."""
    report = read_json(matrix / "report.json")
    if not report["passed"] or report != read_json(HERE / "qualified-current.json"):
        raise ValueError("Use the complete current reference qualification")
    cases = report["conditions"]["cases"]
    manifest = read_json(HERE / "pilot/names/manifest.json")
    preview = read_json(HERE / "pilot/preview/results.json")
    if preview["sdk"] != report["conditions"]["sdk"] or preview["probe"] != sha(HERE / "scorer/Probe.cs"):
        raise ValueError("The SDK or observer differs from the preview run")
    manifest.update(sdk=preview["sdk"], probe=preview["probe"])
    manifest["feeds"]["Cohesive"] = preview["feed"]
    guide = prior / "Cohesive10/work/SDK.md"
    if sha(guide) != preview["guide"]:
        raise ValueError("Wrong offline preview guide")
    output.mkdir(parents=True, exist_ok=False)
    for arm, expected in manifest["feeds"].items():
        feed = output / arm / "feed"
        shutil.copytree(prior / arm / "feed", feed)
        if files(feed) != expected:
            raise ValueError(f"Wrong sealed feed for {arm}")
        for stage in STAGES:
            key = arm + str(stage)
            packet = output / key
            work = packet / "work"
            shutil.copytree(prior / key, packet)
            starter = verified(matrix, cases, arm, stage - 1)
            shutil.copyfile(starter, work / "Search.cs")
            expected_packet = manifest["packets"][key]
            if arm == "Cohesive":
                shutil.copyfile(guide, work / "SDK.md")
                expected_packet.update({"work/SDK.md": preview["guide"], "work/Search.cs": sha(starter)})
            if files(packet) != expected_packet:
                raise ValueError(f"Unexpected changes to {key}")
            check(work, feed, verified(matrix, cases, arm, stage))
            print(key, "verified", flush=True)
    for stage in range(7, 15):
        check_preview(matrix / f"cohesive{stage}")
        print(stage, "preview passed", flush=True)
    dump(output / "manifest.json", manifest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", type=Path, help="Sealed stage 10 preview packet directory")
    parser.add_argument("matrix", type=Path, help="Trusted local reference qualification directory")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.prior.resolve(), args.matrix.resolve(), args.output.resolve())
