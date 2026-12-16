"""Stage six independent stage-seven workspaces for the pinned fulfillment controllers."""
import argparse
import asyncio
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

import author
from participant import SDK, files

HERE = Path(__file__).resolve().parent
TS = HERE.parent / "typescript"
NODE = "sha256:2eff7bfe375e165896a9398f15ec98647a1882909c9fb31fca16dd3e1dfe3624"
ARMS = ("csharp", "parent", "candidate", "conventional", "effect", "alchemy")


def references(project):
    """Reference only the prebuilt application assemblies in the read-only SDK feed."""
    tree = ET.parse(project)
    group = ET.SubElement(tree.getroot(), "ItemGroup")
    ET.SubElement(group, "Reference", Include="/feed/lib/*.dll")
    tree.write(project)


def prepare_net(folder, arm, builds):
    """Use the qualified stage-six source with a fixed v3 or v4 binding and no evaluator code."""
    work, feed = author.prepare(folder, "Conventional", 7, package_only=True)
    request = author.packet("Conventional", 7)
    if arm != "csharp":
        request = author.packet("Cohesive", 7).replace(
            "The packages include XML documentation.",
            "SDK assemblies and XML documentation are in /feed/lib. Keep the supplied dependency storage layout.")
        start = author.materialize(author.ROOT / "references/Cohesive.cs", 6)
        if arm == "candidate":
            start = start.replace(".Open(name,", ".GroupDependenciesByRoot().Open(name,")
        (folder / "initial.cs").write_text(start)
        (work / "Search.cs").write_text(start)
        library = feed / "lib"
        library.mkdir()
        source = builds / (arm + "measure") / "bin/Release/net10.0"
        for pattern in ("Cohesive*.dll", "Cohesive*.xml", "Microsoft.Extensions.*.dll"):
            for path in source.glob(pattern):
                shutil.copy(path, library)
        references(work / "Search.csproj")
    return work, feed, request


def starter(arm):
    """Remove the extension from the store, keeping the public document types and stage-six orchestration."""
    source = (TS / "store.ts").read_text()
    start = source.index("type Load =")
    source = source[:start] + "type Load = { id: string; reference: string; carrier: string | null };\n" + source[source.index("type Stop ="):]
    source = source.replace("type Child = { id: string; load_id: string; name: string };\n", "")
    source = source.replace('["Stop", "Shipment", "TrackingEvent", "DispatchNote"]', '["Stop"]')
    source = "\n".join(line for line in source.splitlines()
                       if not line.startswith(('  ["Equipment', '  ["Customer', '  ["Profile', '  ["Preferences')))
    start = source.index("    const { rows } = await this.sql.query<Load>")
    end = source.index('    await this.sql.query("delete from documents', start)
    source = source[:start] + (HERE / "stage6.ts").read_text() + source[end:]
    orchestration = "conventional" if arm == "conventional" else "effect"
    combined = source + "\n\n" + (TS / f"{orchestration}.ts").read_text()
    if arm == "alchemy":
        view = (TS / "alchemy.ts").read_text()
        combined += "\n" + view[:view.index("const header")] + """const header = { Id: text, Reference: text, CarrierName: optional };
const collections = {
  Stops: Schema.Array(Schema.Struct({ Id: text, Sequence: Schema.Int, FacilityName: optional }))
};
""" + view[view.index("class HeaderRead"):]
        combined = combined[:combined.index("  initial: { Id:")] + """
  initial: { Id: "", Reference: "", CarrierName: null, Stops: [] },
""" + combined[combined.index("  evolve: {\n    HeaderRead"):]
    return "\n".join(line for line in combined.splitlines()
                     if 'from "./store.js"' not in line and 'from "./effect.js"' not in line) + "\n"


def node_packet(arm):
    """Translate the API vocabulary while preserving all seven cumulative database obligations."""
    tasks = author.packet("Conventional", 7)
    tasks = tasks[tasks.index("## 1."):].replace(
        "Implement ISearch. The host provides an open Npgsql connection, Mongo collection, view name, positive page size in Loads and an unpooled operator source for the same PostgreSQL database. ", "")
    tasks = tasks[:tasks.index("Extend the supplied stage")] + tasks[tasks.index("Storage starts fresh."):]
    tasks = tasks.replace("Use standard .NET, Npgsql and MongoDB.Driver.", "Use pg and mongodb.")
    for old, new in (("InitializeAsync", "initialize"), ("GetAsync", "get"), ("ApplyAsync", "apply"),
                     ("InvalidOperationException", "Error"), ("default System.Text.Json JSON", "JSON")):
        tasks = tasks.replace(old, new)
    stack = {
        "conventional": "Keep conventional async TypeScript orchestration.",
        "effect": "Keep the Effect database service and Effect orchestration for both operations.",
        "alchemy": "Keep Effect orchestration and extend the Alchemy Domain aggregate and view. The host supplies the exported project function to Store. Use it for every document.",
    }
    return (HERE / "node.md").read_text() + "\n" + tasks + "\n" + stack[arm]


async def dispatch_node(args, folder):
    """Expose only the editable stage-six implementation and locked offline dependencies."""
    work = folder / "work"
    work.mkdir(parents=True)
    for name in ("package.json", "package-lock.json", "tsconfig.json"):
        shutil.copy(TS / name, work)
    (work / "store.ts").write_text(starter(args.arm))
    shutil.copy(work / "store.ts", folder / "initial.ts")
    await author.dispatch(args, work, node_packet(args.arm), NODE,
                          ["-v", f"{args.modules.resolve()}:/node_modules:ro", "-e", "HOME=/tmp"],
                          files(work), "store.ts")


async def run(args):
    """Dispatch one fresh extension attempt using the shared budget and submission checks."""
    args.stage = 7
    folder = args.folder.resolve()
    if args.arm in ARMS[:3]:
        work, feed, request = prepare_net(folder, args.arm, args.builds)
        await author.dispatch(args, work, request, SDK, ["-v", f"{feed}:/feed:ro"],
                              {**files(work), **files(feed)}, "Search.cs")
    else:
        await dispatch_node(args, folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("provider", choices=("gpt", "claude"))
    parser.add_argument("arm", choices=ARMS)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--builds", type=Path)
    parser.add_argument("--modules", type=Path)
    asyncio.run(run(parser.parse_args()))
