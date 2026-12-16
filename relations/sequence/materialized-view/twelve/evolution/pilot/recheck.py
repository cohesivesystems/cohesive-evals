"""Check alternate observations on trusted commands and replay sealed answers in isolated graders."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from diagnostic import observe_reverse_arrays
from evaluate import evaluate, project
from report import result
import grade
from evolution.qualify import checks
from freeze import HERE
from turn import verify
from cohesive_evals.evidence import dump, read_json, sha


def controls(root):
    """Run the actual command callback and EV-10 assertion without executing any submitted code."""
    with TemporaryDirectory() as directory:
        work = Path(directory)
        packet = root / "Conventional11/work"
        project = (packet / "Search.csproj").read_text().replace("/feed", str(root / "Conventional/feed"))
        (work / "Controls.csproj").write_text(project.replace("<PropertyGroup>", "<PropertyGroup><OutputType>Exe</OutputType>"))
        shutil.copyfile(packet / "packages.lock.json", work / "packages.lock.json")
        probe = work / "Probe.cs"
        shutil.copyfile(HERE / "scorer/Probe.cs", probe)
        observe_reverse_arrays(work)
        digest = sha(probe)
        # Lift the local callback into the same class to pass synthetic driver parameters.
        code = probe.read_text().replace("        void Observe(", "    }\n    public void Observe(")
        probe.write_text(code.replace("    }\n\n    public readonly List<int> ReverseLimits",
                                      "\n    public readonly List<int> ReverseLimits"))
        case = (HERE / "cases/10.cs.txt").read_text()
        assertion = case[case.index("    var pairArgs"):case.index('    Next("EV-10-2")')]
        program = Path(__file__).with_name("ObserverControls.cs.txt").read_text()
        (work / "Program.cs").write_text(program.replace("// Insert the unchanged EV-10-1 pair assertion here.", assertion))
        subprocess.run(["dotnet", "run", "--project", "Controls.csproj"], cwd=work, check=True)
        return digest


def replay(base, matrix, output):
    """Calibrate each reference and rerun every submission against one observer digest."""
    root = base / "locked"
    entries = verify(root)["schedule"]
    digest = controls(root)
    print("Probe", digest, flush=True)
    archive = read_json(HERE / "pilot/results/results.json")
    if sha(matrix / "report.json") != archive["qualification"]:
        raise ValueError("Wrong qualification matrix")
    cases = read_json(HERE / "qualified.json")["conditions"]["cases"]
    expected = {row["name"]: row for row in archive["runs"]}

    def run(entry, calibration=False):
        """Resume only matching records and reject changed inputs or infrastructure failures."""
        name = entry["name"]
        packet = entry["arm"] + str(entry["stage"])
        target = output / ("controls" if calibration else "answers") / (packet if calibration else name)
        if not (target / "grade.json").exists():
            evaluate(root, matrix, base / "live", entry, target, calibration, observe_reverse_arrays)
        record = read_json(target / "grade.json")
        if (record["diagnosticProbe"] != digest or record["images"] != archive["images"]
                or record["name"] != name or record["calibration"] != calibration):
            raise ValueError(f"Changed conditions for {name}")
        outcome = result(record, entry["stage"], name)
        if record["scorer"] != cases[packet.lower()]["scorer"]:
            raise ValueError(f"Changed scorer for {packet}")
        if calibration and (record["source"] != cases[packet.lower()]["source"]
                            or outcome["kind"] != "passed"):
            raise ValueError(f"Calibration failed for {packet}")
        if not calibration:
            row = expected[name]
            previous = row.get("arrays", row.get("replay", row))
            if record["source"] != row["source"] or any(previous[k] != v for k, v in outcome.items()):
                raise ValueError(f"Changed answer or outcome for {name}")

    with ThreadPoolExecutor(max_workers=3) as workers:
        packets = {(e["arm"], e["stage"]): e for e in entries}
        list(workers.map(lambda entry: run(entry, True), packets.values()))
        list(workers.map(run, entries))
    print(f"Matched {len(packets)} references and {len(entries)} archived diagnostic outcomes")
    return dict(matchedReferences=len(packets), matchedAnswers=len(entries), probe=digest)


def adapted(name, text):
    """Make explicit, unscored application repairs in disposable copies only."""
    if name.startswith("gpt-"):
        for variable in ("units", "unitTypes", "equipmentRows", "typeRows"):
            text = text.replace(f"page.Bind({variable}.Values)", f"page.BindLookup({variable})")
        return text
    if "cumulative" in name:
        return text.replace("string AssignmentId,", "string Id,").replace("x => x.AssignmentId", "x => x.Id")
    # The independent answer declares primary traversals without a path to populate them.
    return text.replace("inputs.Supply(rows);", """inputs.Supply(rows);
                inputs.Supply(inputs.Root.Optional(units, l => l.EquipmentId, (l, u) => new { l.Id, u })
                    .Optional(kinds, x => x.u?.TypeId, (x, k) => new Primary(x.Id, k?.Name)));""").replace(
        "var equipment = loads.Optional<Equipment>(l => l.EquipmentId);", "var primary = loads.Optional<Primary>(l => l.Id);").replace(
        "var types = loads.Optional<Equipment, EquipmentType>(equipment, e => e.TypeId);", "").replace(
        "types, t => t.Name", "primary, t => t.Name") + "\nsealed record Primary(string Id, string? Name);\n"


def stage_eleven(base, matrix, output, sdk, matched):
    """Swap two SDK assemblies, calibrate, then isolate unchanged sources from application repairs."""
    root = base / "locked"
    entries = [e for e in verify(root)["schedule"] if e["stage"] == 11 and e["arm"] == "Cohesive"]
    with TemporaryDirectory() as directory:
        feed = Path(directory) / "feed"
        shutil.copytree(root / "Cohesive/feed", feed)
        libraries = {}
        for dll in ("Cohesive.Relations.dll", "Cohesive.Adapters.Postgres.dll"):
            shutil.copyfile(sdk / dll, feed / "lib" / dll)
            libraries[dll] = sha(feed / "lib" / dll)

        def run(entry, mode):
            """Never execute archived answers outside the disconnected grading container."""
            name = entry["name"]
            target = output / "sdk" / mode / name
            target.mkdir(parents=True, exist_ok=True)
            calibration = mode == "reference"
            source = (matrix / "cohesive11/references/Cohesive.cs" if calibration
                      else HERE / "pilot/results" / (name + ".cs"))
            baseline = output / ("controls/Cohesive11" if calibration else "answers/" + name)
            expected = read_json(baseline / "grade.json")
            if sha(source) != expected["source"]:
                raise ValueError(f"Wrong stage 11 source for {name}")
            with ExitStack() as stack:
                work = Path(stack.enter_context(TemporaryDirectory()))
                project(work, root / "Cohesive11/work", matrix, entry, source)
                observe_reverse_arrays(work)
                if sha(work / "Probe.cs") != expected["diagnosticProbe"]:
                    raise ValueError("Observer mismatch")
                answer = work / "Search.cs"
                if mode in ("adapted", "budget"):
                    text = adapted(name, answer.read_text())
                    if mode == "budget":
                        text = text.replace("Dependencies: 1200", "Dependencies: 32 * Math.Max(size, 100)")
                    answer.write_text(text)
                grade_record = grade.exercise(stack, work, feed, target, "Cohesive", 7,
                                              extra_checks=tuple(checks(11)[11:]), reopen=True)
                outcome = result(grade_record, 11, name)
                dump(target / "comparison.json", dict(mode=mode, original=sha(source), source=sha(answer),
                                                     libraries=libraries, **outcome))
                print(mode, name, outcome, flush=True)
                if calibration and outcome["kind"] != "passed":
                    raise RuntimeError("SDK calibration failed")

                return dict(name="reference" if calibration else name, mode=mode, source=sha(answer), **outcome)

        records = [run(entries[0], "reference")]
        with ThreadPoolExecutor(max_workers=2) as workers:
            for mode in ("unchanged", "adapted"):
                records.extend(workers.map(lambda entry: run(entry, mode), entries))
        cumulative = next(e for e in entries if e["name"] == "claude-Cohesive-cumulative-11")
        records.append(run(cumulative, "budget"))
        dump(output / "recheck.json", dict(
            archive=sha(HERE / "pilot/results/results.json"),
            controls=sha(HERE / "pilot/ObserverControls.cs.txt"), runner=sha(Path(__file__)),
            **matched,
            libraries=libraries, comparisons=records))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sdk", type=Path)
    args = parser.parse_args()
    matched = replay(args.base.resolve(), args.matrix.resolve(), args.output.resolve())
    if args.sdk:
        stage_eleven(args.base.resolve(), args.matrix.resolve(), args.output.resolve(), args.sdk.resolve(), matched)
