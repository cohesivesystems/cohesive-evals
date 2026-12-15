"""Qualify only the new source bindings against the frozen twelve-input reference and controls."""
import argparse
from pathlib import Path
import xml.etree.ElementTree as ET

from compare import BASE, HERE, build, compile_sdk, pilot, read_json, sha, verification_run, capture, run

REVISION = "90250be98e70a41890aa8053db746890a80e493c"


def qualify_bindings(output, sdk):
    """Stage a pinned SDK and constructor in a disposable copy, rejecting any verdict drift."""
    previous = read_json(HERE / "qualified.json")["conditions"]
    for path, digest in previous["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Requalify changed input {path}")
    with verification_run(output, "bindings", pilot.VerdictError) as session, pilot.mongo(session) as (port, image):
        archive = output / "sdk.tar"
        run("git", "archive", "-o", archive, REVISION, "Directory.Build.props", "src", cwd=sdk)
        run("tar", "-xf", archive, cwd=output)
        template = output / "template"
        build(template, "Cohesive")
        # Keep the qualified projection, delivery handlers and independent scorer byte-for-byte.
        source = template / "references/Cohesive.cs"
        original = source.read_text()
        start = original.index("    public Search(")
        end = original.index("    static RootedRelation<Document> Build()")
        source.write_text("using Cohesive.Adapters.MongoDB;\n" + original[:start]
                          + (HERE / "bindings.cs").read_text() + "\n" + original[end:])
        adapters = output / "src/adapters"
        project = template / "LoadSearch.csproj"
        tree = ET.parse(project)
        mongo = adapters / "Cohesive.Adapters.MongoDB/Cohesive.Adapters.MongoDB.csproj"
        ET.SubElement(tree.find("ItemGroup"), "ProjectReference", Include=str(mongo))
        tree.write(project)
        grade = output / "grade"
        compile_sdk(grade, template, adapters / "Cohesive.Adapters.Postgres/Cohesive.Adapters.Postgres.csproj")
        cases = {}
        for mode in ("reference", "drop-type", "drop-move"):
            name = "cohesive_" + mode.replace("-", "_")
            session.condition = name
            capture("docker", "exec", session.container, "createdb", "-U", "postgres", name)
            log = grade / f"{name}.log"
            pilot.run_scorer(session, port, grade, name, log, mode)
            cases[name] = read_json(log)
            if cases[name] != previous["cases"][name]:
                raise pilot.VerdictError(name, str(cases[name]))
        session.report(dict(mongoImageId=image, dotnet=capture("dotnet", "--version"), revision=REVISION,
                            source=sha(source), cases=cases, inputs={path: sha(HERE / path) for path in
                            ("bindings.py", "bindings.cs", "compare.py", "qualified.json")}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    qualify_bindings(args.output.resolve(), args.sdk.resolve())
