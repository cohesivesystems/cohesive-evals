"""Run the twelve-input scorer against a pinned, generic Lean/Rust host."""
import argparse
import importlib
import json
import os
from pathlib import Path
import shutil
import sys
from unittest.mock import patch

from cohesive_evals.errors import AdapterError
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.lean_rust import COMPILER, HOST
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run
from build import SDK

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASE = ROOT.parent
wide = importlib.import_module("relations.sequence.materialized-view.twelve.qualify")
pilot = wide.pilot
sys.path.insert(0, str(BASE / "lean-rust"))
from probe import LOGGING
from scorer.defects import replace


def bridge():
    """Extend the six-stage fixture translator and trace observer on a private copy."""
    source = (BASE / "lean-rust/Bridge.cs").read_text()
    kinds = {"Customer": "customers", "Equipment": "equipment", "EquipmentType": "equipmentTypes",
             "Preferences": "preferences", "Profile": "profiles", "Shipment": "shipments",
             "TrackingEvent": "events", "DispatchNote": "notes"}
    marker = 'typeof(T) == typeof(Facility)'
    cases = ''.join(f'typeof(T) == typeof({kind}) ? "{name}" :\n            ' for kind, name in kinds.items())
    source = replace(source, marker, cases + marker)
    source = replace(source, 'IMongoCollection<Facility> facilities', 'IMongoDatabase db')
    source = replace(source, 'directory = facilities.Database;', 'directory = db;')
    source = replace(source, 'cmd.GetValue("find", "") != "facilities"',
                     'cmd.GetValue("find", "").AsString is not ("facilities" or "preferences" or "profiles")')
    source = replace(source, '("facilities" or "carriers")',
                     '("facilities" or "carriers" or "customers" or "equipment" or "equipmentTypes" or "profiles" or "preferences")')
    marker = 'probe.Facilities.Add(keys.Select(key => key.AsString).ToArray());'
    source = replace(source, marker, marker + '\n            probe.Record(cmd["find"].AsString, probe.Facilities.Last());')
    source = replace(source, 'reverseInput, carrierBatches = carriers', 'reverseInput, sources = probe.Batches, carrierBatches = carriers')
    source = replace(source, "Observer.Scans.AddRange(trace.Scans);",
                     "Observer.Scans.AddRange(trace.Scans);\n            Observer.ScanCursors.AddRange(trace.ScanCursors);")
    source = replace(source, "probe.Scans.Add(", 'probe.ScanCursors.Add(cursor ?? "");\n                probe.Scans.Add(')
    marker = '            else if (sql.StartsWith("INSERT INTO public.cohesive_paged_documents"))'
    source = replace(source, marker, (HERE / "Observe.cs.inc").read_text() + marker)
    source = replace(source, "loads|stops|truncated_stops|carriers",
                     "loads|stops|truncated_stops|carriers|equipment|equipment_types|customers|shipments|tracking_events|dispatch_notes")
    return source


def stage(folder, sdk):
    """Keep all assertions, fixture mutations and controls in the original scorer."""
    folder.mkdir()
    shutil.copy(BASE / "LoadSearch.csproj", folder)
    shutil.copy(BASE / "locks/Conventional.json", folder / "packages.lock.json")
    shutil.copy(ROOT / "Contract.cs", folder)
    shutil.copytree(ROOT / "scorer", folder / "scorer")
    probe = folder / "scorer/Probe.cs"
    marker = "    public Probe()"
    probe.write_text(replace((BASE / "scorer/Probe.cs").read_text(), marker, """
    // A fresh trace observes exactly one Rust process.
    public readonly Dictionary<string, List<string[]>> Batches = [];
    public void Record(string input, string[] keys)
    {
        if (!Batches.TryGetValue(input, out var reads)) Batches.Add(input, reads = []);
        reads.Add(keys);
    }

""" + marker))
    program = folder / "scorer/Program.cs"
    source = replace(program.read_text(), "using var probe = new Probe();",
                     "using var probe = new Probe();\nSearch.Observer = probe; Search.MongoPort = args[1];")
    marker = '    Next("shared");'
    source = replace(source, marker, (HERE / "Supplement.cs.inc").read_text() + marker)
    program.write_text(replace(source, '"documents", builds = "builds"',
                               '"cohesive_paged_documents", builds = "cohesive_paged_generations"'))
    (folder / "references").mkdir()
    entry = folder / "references/LeanRust.cs"
    entry.write_text(bridge())
    pilot.build_locked(folder, "LeanRust")
    model = folder / "Search.lean"
    shutil.copy(HERE / model.name, model)
    artifact = folder / "view.cohesive"
    run(sdk / COMPILER, "mapping-backfill", model, artifact, cwd=sdk / "lean")
    return dict(bridge=sha(entry), observer=sha(probe), program=sha(program), artifact=sha(artifact))


def checked(sdk):
    """Reject an incorrect pinned archive or replacement binaries."""
    record = read_json(sdk / "build.json")
    if record["sdk"] != SDK or any(record[key] != sha(sdk / file)
                                   for key, file in (("archive", "sdk.tar"), ("host", HOST), ("compiler", COMPILER))):
        raise AdapterError("configuration", "Unexpected SDK build")
    return record


def inputs():
    """Bind each rerun to the reviewed fixture, adapter, compiler recipe and model."""
    files = [HERE / name for name in ("run.py", "build.py", "Observe.cs.inc", "Supplement.cs.inc", "Search.lean")]
    files += [BASE / name for name in ("LoadSearch.csproj", "locks/Conventional.json", "qualify.py",
              "scorer/Probe.cs", "scorer/defects.py", "lean-rust/Bridge.cs", "lean-rust/probe.py")]
    files += [ROOT / name for name in ("qualify.py", "Contract.cs", "scorer/Program.cs", "scorer/Schema.cs", "qualified.json")]
    files.append(BASE.parents[2] / "cohesive_evals/lean_rust.py")
    return {str(f.relative_to(BASE.parents[2])): sha(f) for f in files}


def qualify(sdk, output):
    """Compare three independent databases with the original C# qualification."""
    build = checked(sdk)
    with verification_run(output, "wide", pilot.VerdictError, server_args=LOGGING) as session:
        folder = output / "LeanRust"
        staged = stage(folder, sdk)
        reference = read_json(ROOT / "qualified.json")["conditions"]["cases"]
        cases = {}
        with pilot.mongo(session) as (port, image), patch.dict(os.environ, MV_HOST=str(sdk / HOST)):
            for mode in ("reference", "drop-type", "drop-move", "supplement"):
                name = mode.replace("-", "_")
                session.condition = mode
                capture("docker", "exec", session.container, "createdb", "-U", "postgres", name)
                path = folder / f"{mode}.log"
                pilot.run_scorer(session, port, folder, name, path, mode)
                result = read_json(path)
                if mode == "supplement":
                    if result != {"deliveries": 9}:
                        raise pilot.VerdictError(mode, str(result))
                elif result != reference["cohesive_" + name] or result != reference["conventional_" + name]:
                    raise pilot.VerdictError(mode, str(result))
                cases[mode] = result
                trace = folder / "pages.jsonl"
                trace.rename(output / f"{mode}.jsonl")
        if checked(sdk) != build:
            raise AdapterError("configuration", "SDK changed during scoring")
        pages = [json.loads(line) for line in (output / "reference.jsonl").read_text().splitlines()]
        supplement = [json.loads(line) for line in (output / "supplement.jsonl").read_text().splitlines()]
        session.report(dict(supplement=supplement, build=build, mongoImage=pilot.MONGO, mongoImageId=image,
                            dotnet=capture("dotnet", "--version"), cases=cases,
                            inputs=inputs(), staged=staged, pages=pages))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(BASE.parents[2]):
        parser.error("Choose a fresh directory outside the repository")
    qualify(args.sdk.resolve(), args.output.resolve())
