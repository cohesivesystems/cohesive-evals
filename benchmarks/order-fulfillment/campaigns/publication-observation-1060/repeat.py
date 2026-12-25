"""Repeat the frozen #361 telemetry workload with one pinned runtime and matching discovery."""
import asyncio
import csv
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "publication-telemetry-361"
TASK = HERE.parents[1] / "tasks/publication-telemetry"
sys.path[:0] = [str(TASK), str(BASE)]
from checkpoint import files, read_json, record, sha
from campaign import CALIBRATION, MODEL, SECONDS, author, catalog, freeze, grade, sizes, tool_digest
from audit import audit

CS = "cohesive-mcp"
REVISIONS = {
    "395": "49689cb48e5ab523e6653e1a1f3409ed9f54c4f8",
    "386": "16564687bd8cb61bb133020485644e1fcaaed861",
    "1060": "4550e4141dd5061b704feaf7ceb077e16037f75b",
    "375": "ca46a6c41fee0552773de523439840733ae7234e",
}
SDK = REVISIONS["1060"]
INSPECTION = False
RUNTIME = SDK == REVISIONS["386"]
LIVE = HERE.parent / "publication-runtime-386"
PERFORMANCE = False
PERF = HERE.parent / "publication-performance-393"
TRACE_TOOLS = "59e00579d204816cae455592d28b9eaaadd3ca02"
PERF_REVISION = "793efe76523b3ddb5b2148a3cb16ef737566d454"


def pins(root, binary):
    """Refuse any changes to the controller, request, initial stores, application or evaluator."""
    base = read_json(BASE / "pins.json")
    controls = read_json(BASE / "controls.json")[CS]
    stage = root / "stages" / CS
    prior = stage / "evidence" / CS
    work = root / "trees" / CS / "work"
    source = files(work)
    for name in ("packages.lock.json", "src/Fulfillment.Application/packages.lock.json"):
        del source[name]
    manifest = read_json(root / "original.json")
    for name, digest in source.items():
        if name.startswith("packages/Cohesive."):
            continue
        if name.endswith(".csproj"):
            import hashlib
            digest = hashlib.sha256((work / name).read_bytes().replace(SDK[:8].encode(), b"55be1866")).hexdigest()
        if manifest[name] != digest:
            raise ValueError(f"Changed starter file {name}")
    if sorted(name for name in manifest if not name.startswith("packages/Cohesive.") and not name.endswith("packages.lock.json")) != sorted(
            name for name in source if not name.startswith("packages/Cohesive.")):
        raise ValueError("Changed starter files")
    checks = dict(model=MODEL, seconds=SECONDS, tokens=CALIBRATION.limit, policy=CALIBRATION.name,
                  controller=subprocess.check_output(["codex", "--version"], text=True).strip(),
                  execServer=sha(binary), task=sha(TASK / "task.md"),
                  harness={name: sha(TASK / name) for name in base["harness"]})
    if any(base[key] != value for key, value in checks.items()):
        raise ValueError("Protocol drift")
    if sha(prior / "database.dump") != controls["database"] or sha(prior / "search.tar.gz") != controls["search"]:
        raise ValueError("Store drift")
    if read_json(root / "parity.json")["snapshot"] != sha(root / "packages.json"):
        raise ValueError("Discovery snapshot drift")
    if read_json(root / "reference.json")["kind"] != "passed":
        raise ValueError("Reference upgrade did not qualify")
    fixed = dict(checks, sdk=SDK, tools=base["tools"], discovery=tool_digest(root / "tools"),
                snapshot=sha(root / "packages.json"), tree=tool_digest(work), stage=tool_digest(stage),
                packet=sha(stage / "task.md"), database=controls["database"], search=controls["search"],
                runner=sha(Path(__file__)), order=sha(root / "order.json"))
    if INSPECTION:
        historical = read_json(HERE.parent / "publication-context-375/pins.json")
        changes = {"runner", "discovery"}
        if RUNTIME:
            # Only SDK package pins and their regenerated locks/snapshots differ in the starter.
            changes.update({"sdk", "tree", "stage", "snapshot"})
        if any(fixed[key] != value for key, value in historical.items() if key not in changes):
            raise ValueError("Unexpected drift from #375")
        export = read_json(root / "inspection.json")
        if export["database"] != fixed["database"] or export["export"] != read_json(root / "parity.json")["database"]:
            raise ValueError("Database inspection provenance drift")
        for tool in ("Cohesive.Sdk.Cli", "Cohesive.Adapters.Mcp.Development"):
            if sha(root / "tools" / tool / "cohesive.database.json") != export["export"]:
                raise ValueError("Database inspection content drift")
        fixed.update(tools=sorted([*fixed["tools"], "database"]), inspection=export,
                     toolSource="0ab53e9c412f4514db0f25717e3b3940064f8c1d")
        if RUNTIME:
            if not read_json(root / "parity.json").get("live"):
                raise ValueError("Missing runtime parity evidence")
            fixed.update(tools=sorted([*fixed["tools"], "publication"]), toolSource=SDK,
                         runtimeTools=sha(LIVE / "runtime_tools.py"),
                         controllerSource=sha(HERE.parents[3] / "cohesive_evals/harness/codex.py"),
                         sourceBase=historical["sdk"], inspectionDelta="0ab53e9c")
    if PERFORMANCE:
        trace = SDK == REVISIONS["395"]
        evidence = read_json(root / "parity.json")["live"]
        if not evidence.get("performance") or not evidence.get("routes"):
            raise ValueError("Missing cost or routing qualification")
        fixed.update(tools=sorted([*fixed["tools"], "performance"]), toolSource=TRACE_TOOLS if trace else PERF_REVISION,
                     performanceTools=sha(PERF / "performance_tools.py"))
        previous = read_json((PERF if trace else LIVE) / "pins.json")
        changes = {"runner", "discovery", "toolSource"}
        if trace:
            del fixed["sourceBase"], fixed["inspectionDelta"]
            changes.update({"sdk", "tree", "stage", "snapshot", "sourceBase", "inspectionDelta"})
            snippets = read_json(root / "parity.json")["examples"]
            if ("PublicationTag.FromHeaders" not in snippets["ExecuteTaggedAsync"]["content"] or
                    "PublicationScanMeter" not in snippets["ElasticPublicationFixture"]["content"]):
                raise ValueError("Missing trace or scan example")
        else:
            changes.update({"tools", "runtimeTools"})
        for name, value in previous.items():
            if name not in changes and fixed[name] != value:
                raise ValueError(f"Unexpected change from the previous inspection campaign in {name}")
    return fixed


def prepare(root, binary, original):
    """Bind the packet and application manifest to the published historical comparison."""
    if (root / "pins.json").exists():
        raise FileExistsError("Already frozen")
    base = read_json(BASE / "pins.json")
    if tool_digest(original / "trees" / CS / "work") != base["trees"][CS] or tool_digest(original / "stages") != base["stages"]:
        raise ValueError("Unexpected baseline")
    if sha(original / "stages" / CS / "task.md") != sha(root / "stages" / CS / "task.md"):
        raise ValueError("Author packet drift")
    record(root / "original.json", files(original / "trees" / CS / "work"))
    record(root / "order.json", [r for r in read_json(BASE / "order.json") if r["arm"] == CS])
    record(root / "pins.json", pins(root, binary))


def run(root, binary, slot):
    """Author once, grade against pristine stores and preserve the original patch and evidence."""
    fixed = read_json(root / "pins.json")
    if pins(root, binary) != fixed:
        raise ValueError("Frozen campaign drift")
    entry = read_json(root / "order.json")[slot]
    run_trial(root, binary, slot, entry, fixed, CALIBRATION, runtime=RUNTIME, performance=PERFORMANCE)


def run_trial(root, binary, slot, entry, fixed, policy, *, runtime=False, performance=False):
    """Run a validated slot on isolated inputs, retaining any existing submission on resume."""
    arm = entry["arm"]
    stage = root / "stages" / arm
    image = None
    if arm != CS:
        image = read_json(stage / "evidence" / arm / "checkpoint.json")["image"]
    session = root / "runs" / entry["id"]
    saved = root / "frozen" / entry["id"]
    source = root / "trees" / arm / "work"

    def discovery(work):
        """Return the published catalog under the same tool allowlist as the prior campaign."""
        config, mounts = catalog(root, work)
        if runtime:
            from runtime_tools import ENV, live_server
            extra = []
            if performance:
                import performance_tools
                extra = performance_tools.ENV
            config = dict(config, server=live_server(config["server"], "__participant__", extra))
            mounts = [*mounts, *ENV, *extra]
        return dict(config, tools=fixed["tools"]), mounts

    if not session.exists():
        asyncio.run(author(arm, root / "trees", binary, session, None, None, stage=stage,
                           search=True, policy=policy, node_image=image,
                           catalog=discovery if arm == CS else None))
    summary = read_json(session / "session.json")
    if summary["stop"] not in ("completed", "token-budget", "wall-budget") or not summary["usage"]:
        raise ValueError("Incomplete controller turn")
    work = session / "work"
    if not (session / "grade.json").exists():
        record(session / "grade.json", grade(root, arm, work))
    result = read_json(session / "grade.json")
    if not saved.exists():
        freeze(source, session, saved, source_only=not (session / "checkpoint.json").exists())
        record(saved / "grade.json", result)
    actual, before = sizes(work), sizes(source)
    metrics = dict(slot=slot, arm=arm, trial=entry["repeat"], patch=sha(saved / "submission.patch"),
                   kind=result["kind"], assertion=result.get("assertion"), reads=result.get("reads"),
                   charged=summary["budget"]["charged"], gross=summary["usage"]["totalTokens"],
                   seconds=summary["elapsedSeconds"], stop=summary["stop"],
                   production=actual["production"] - before["production"], tests=actual["tests"] - before["tests"])
    record(saved / "metrics.json", metrics)
    print(audit(root, slot, entry), flush=True)


def batch(root, binary):
    """Run the five predeclared slots serially, auditing all completed rows on resume."""
    rows = []
    for slot, entry in enumerate(read_json(root / "order.json")):
        print(time.strftime("%H:%M:%S"), slot, entry["id"], flush=True)
        if not (root / "frozen" / entry["id"] / "metrics.json").exists():
            with (root / f"trial-{slot}.log").open("a") as log:
                subprocess.run([sys.executable, __file__, root, binary, "run", str(slot), *sys.argv[4:]], check=True, stdout=log, stderr=log)
        rows.append(audit(root, slot, entry))
        with (root / "results.csv").open("w") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    root, binary = map(Path, sys.argv[1:3])
    # A campaign selector follows the existing positional arguments. Carry it into every subprocess.
    selector = 4 if sys.argv[3] == "batch" else 5
    if len(sys.argv) > selector:
        key = sys.argv[selector]
        PERFORMANCE = key in ("393", "395")
        if PERFORMANCE:
            sys.path.insert(0, str(PERF))
            if key == "393":
                key = "386"
        RUNTIME = key in ("386", "395")
        INSPECTION = RUNTIME or key == "384"
        SDK = REVISIONS["375" if key == "384" else key]
        if RUNTIME:
            sys.path.insert(0, str(LIVE))
    if sys.argv[3] == "prepare":
        prepare(root, binary, Path(sys.argv[4]))
    elif sys.argv[3] == "run":
        run(root, binary, int(sys.argv[4]))
    elif sys.argv[3] == "batch":
        batch(root, binary)
    else:
        raise ValueError("Expected prepare, run or batch")
