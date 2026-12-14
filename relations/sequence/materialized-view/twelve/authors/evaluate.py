"""Rebuild only a frozen stage-seven submission inside the disconnected database sandbox."""
import argparse
from contextlib import ExitStack
from pathlib import Path
import shutil
import tempfile
import xml.etree.ElementTree as ET

from campaign import ARMS, TS, references
import author
import grade
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.runtime import capture
from participant import SDK, stage_packages
from typescript_compare import substitute


def bridge(work, source, runtime):
    """Reuse the qualified driver classifier and worker without reading allocation counters on Node 24."""
    scorer = work / "scorer"
    shutil.copy(TS / "Bridge.cs", work / "references/Conventional.cs")
    shutil.copy(TS / "Metric.cs", scorer)
    substitute(work / "references/Conventional.cs", ("../node/dist/worker.js", "node/dist/worker.js"))
    substitute(scorer / "Probe.cs",
               ("        void Observe(", "    }\n    public void Observe("),
               ("        }\n    }\n\n    public readonly List<int> ReverseLimits",
                "        }\n\n    public readonly List<int> ReverseLimits"))
    substitute(scorer / "Program.cs",
               ("await using var live =", "using var bridge = new Bridge(args, probe);\nawait using var live ="))
    node = work / "node"
    node.mkdir()
    for name in ("package.json", "tsconfig.json", "worker.ts"):
        shutil.copy(TS / name, node)
    shutil.copy(source, node / "store.ts")
    worker = node / "worker.ts"
    text = worker.read_text()
    # Only implementation code is assessed by tsc. The private worker consumes
    # JavaScript exports and imposes no dependency on names of internal TS types.
    text = text[:text.index("const implementation")] + 'const implementation = await import("./store.js");\n' + text[text.index("const connect"):]
    worker.write_text("// @ts-nocheck\n" + text.replace("function allocated() {", "function allocated() {\n  if (grade) return 0;"))
    return ["-v", f"{runtime}/node-linux:/usr/local/bin/node:ro",
            "-v", f"{runtime}/node/node_modules:/node_modules:ro"]


HOLDOUT = ("siblings", "move-delete", "fanout-retry")


def evaluate(arm, source, output, runtime, feed, *, holdout=False, mode="reference", scorer=None,
             extra_checks=()):
    """Isolate all participant code, retain logs and separate operational failures from mismatches."""
    output.mkdir()
    with ExitStack() as stack:
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        work = tmp / "work"
        work.mkdir()
        (work / "references").mkdir()
        project = work / "LoadSearch.csproj"
        root = author.ROOT
        shutil.copy(root / "LoadSearch.csproj", project)
        shutil.copy(root / "twelve/Contract.cs", work)
        shutil.copytree(root / "twelve/scorer", work / "scorer")
        shutil.copy(root / "scorer/Probe.cs", work / "scorer")
        lock = work / "packages.lock.json"
        shutil.copy(root / "locks/Conventional.json", lock)
        packages = tmp / "feed"
        packages.mkdir()
        stage_packages(lock, root / "sdk", Path.home() / ".nuget/packages", packages)
        if holdout:
            marker = "    passed.Add(check);\n    Console.WriteLine"
            extra = Path(__file__).with_name("Holdout.cs.txt").read_text()
            substitute(work / "scorer/Program.cs", (marker, extra + marker))
        if scorer is not None:
            scorer(work / "scorer/Program.cs")
        mounts = []
        if arm in ARMS[3:]:
            mounts = bridge(work, source, runtime)
        else:
            shutil.copy(source, work / "references/Conventional.cs")
            if arm != "csharp":
                shutil.copytree(feed / "lib", packages / "lib")
                references(project)
                tree = ET.parse(project)
                ET.SubElement(tree.find("PropertyGroup"), "DefineConstants").text = "$(DefineConstants);COHESIVE"
                tree.write(project)
        images = {name: capture("docker", "image", "inspect", name, "--format", "{{.Id}}")
                  for name in (grade.IMAGE, grade.MONGO, SDK)}
        record = dict(arm=arm, source=sha(source), images=images)
        try:
            record.update(grade.exercise(stack, work, packages, output, "Conventional", 7, node_mounts=mounts,
                                         extra_checks=(HOLDOUT if holdout else ()) + extra_checks, mode=mode))
        except Exception as error:
            dump(output / "grade.json", dict(record, kind="infrastructure", error=type(error).__name__))
            raise
        dump(output / "grade.json", record)
        return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    folder = args.folder.resolve()
    arm = read_json(folder / "dispatch.json")["arm"]
    arm = "csharp" if arm == "Conventional" else arm
    source = folder / ("submission.cs" if arm in ARMS[:3] else "submission.ts")
    print(evaluate(arm, source, folder / "grade", folder.parent, folder / "feed"))
