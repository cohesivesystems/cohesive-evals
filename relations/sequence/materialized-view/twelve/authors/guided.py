"""Run one stage-seven author with the runnable example available on the two SDK arms."""
import argparse
import asyncio
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

import author
from campaign import prepare_net, run
from participant import SDK, files


def prepare(folder, arm, builds, guide):
    """Keep the stage-six application independent of the offline example project."""
    work, feed, request = prepare_net(folder, arm, builds)
    demo = work / "guide"
    demo.mkdir()
    shutil.copy(guide / "Program.cs", demo)
    project = work / "Search.csproj"
    tree = ET.parse(project)
    ET.SubElement(tree.find("PropertyGroup"), "OutputType").text = "Exe"
    tree.write(demo / "Catalog.csproj")
    shutil.copy(work / "packages.lock.json", demo)
    tree = ET.parse(project)
    ET.SubElement(tree.find("ItemGroup"), "Compile", Remove="guide/**/*.cs")
    tree.write(project)
    request += "\nSee guide/Program.cs for independent collections, a chained optional lookup and bounded reads. Run dotnet run --project guide offline. The example is excluded from your submission."
    return work, feed, request


async def guided(args):
    """Reuse the calibrated authoring protocol for controls and guided SDK trials."""
    if args.arm not in ("parent", "candidate"):
        return await run(args)
    args.stage = 7
    work, feed, request = prepare(args.folder.resolve(), args.arm, args.builds, args.guide)
    await author.dispatch(args, work, request, SDK, ["-v", f"{feed}:/feed:ro"],
                          {**files(work), **files(feed)}, "Search.cs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("provider", choices=("gpt", "claude"))
    parser.add_argument("arm", choices=("parent", "candidate"))
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--builds", type=Path, required=True)
    parser.add_argument("--guide", type=Path, required=True)
    asyncio.run(guided(parser.parse_args()))
