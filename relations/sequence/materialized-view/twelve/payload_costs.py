"""Compare sending verified document payloads as text with parsing them as PostgreSQL JSONB."""
import argparse
import json
from pathlib import Path
import shutil

from fanout_profile import (ARMS, HERE, capture, containers, instrument, pilot, read_json, run, sha,
                            substitute, verification_run)
from skew_tail import admit, idle, response, ticks, worker


def stage(output, builds, clients, sdk, baseline):
    """Capture page strings in memory and replay only after verification, outside the operation timer."""
    instrument(output, builds, clients, sdk, baseline)
    root = output / baseline["revision"] / "src"
    hosts = {}
    for arm, variant in zip(ARMS, ("Conventional", "Cohesive"), strict=True):
        folder = output / ("build-" + arm)
        if arm == "compiled":
            meter = root / "Cohesive.Relations/LinuxPhases.cs"
            source = root / "adapters/Cohesive.Adapters.Postgres/PostgresRootedView.cs"
            anchor = 'LinuxPhases.Enter("setup");\n        var conflict'
        else:
            meter = folder / "scorer/LinuxPhases.cs"
            source = folder / "references/Conventional.cs"
            anchor = 'LinuxPhases.Enter("write");\n        await Command("""\n            insert into documents'
        substitute(meter, ("static long cpu, wall, bytes;", """static long cpu, wall, bytes;
    public static List<string>? Payloads;"""))
        substitute(source, (anchor, "LinuxPhases.Payloads?.Add(json); " + anchor))
        shutil.copy(HERE / "PayloadProbe.cs", folder / "scorer")
        substitute(folder / "scorer/Program.cs",
                   ("int builds = 5;", "int builds = 1;"), ("int cycles = 40;", "int cycles = 2;"),
                   ("LinuxPhases.Start();", 'LinuxPhases.Payloads = mode == "busy" ? [] : null; LinuxPhases.Start();'),
                   ("items, phases, costs", "items, phases, costs, payload = LinuxPhases.Payloads is null ? null : "
                    "await PayloadProbe.Replay(sql, LinuxPhases.Payloads, expected.Length, sizesToTest[pageIndex])"))
        run("dotnet", "build", "-c", "Release", "--no-restore", "-p:Variant=" + variant, cwd=folder)
        hosts[arm] = {}
        for name in ("LoadSearch.dll", "Cohesive.Relations.dll", "Cohesive.Adapters.Postgres.dll"):
            path = output / arm / name
            if path.exists():
                shutil.copy(folder / "bin/Release/net10.0" / name, path)
                hosts[arm][name] = sha(path)
    return hosts


def measure(output, builds, clients, sdk):
    """Run opposite size orders and require original verification before retaining replay timings."""
    prior = read_json(HERE / "fanout-pages.json")
    baseline = prior["conditions"]
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "payload", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        hosts = stage(output, builds, clients, sdk, baseline)
        results = []
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database image")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread pool override")
            for index, arm in enumerate(ARMS):
                name = f"skew{index}payload"
                with worker(client, session, "27017", output / arm, name, True) as process:
                    for step in range(3):
                        session.condition = f"{name}-{step}"
                        windows = admit() if step else []
                        start = ticks()
                        print("run", file=process.stdin, flush=True)
                        samples = json.loads(response(process, session.condition))
                        available = idle(start, ticks())
                        if len(samples) != (7 if step else 1) or samples[-1]["roots"] != (4451 if step else 100000):
                            raise pilot.VerdictError(name, "Wrong workload")
                        if step:
                            # Costs were captured before verification and the first replay reset.
                            busy = samples[-1]
                            writes = []
                            for cost in busy["costs"]:
                                query = cost.pop("query").replace("cohesive_root_source_documents", "cohesive_root_documents")
                                index = statements.index(query)
                                if index in (3, 5, 16):
                                    writes.append(dict(statement=index, **cost))
                            results.append(dict(arm=arm, windows=windows, idle=available, writes=writes,
                                                wallMs=busy["phases"]["write"]["ms"], **busy["payload"]))
                        print(name, step, available, flush=True)
                    if process.wait(timeout=30):
                        raise ValueError("Verifier failed")
        paths = ("payload_costs.py", "PayloadProbe.cs", *read_json(HERE / "fanout-profile.json")["conditions"]["inputs"])
        session.report(dict(revision=baseline["revision"], hosts=hosts, runs=results,
                            linuxImageId=baseline["linuxImageId"], mongoImageId=image,
                            inputs={p: sha(HERE / p) for p in paths}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "clients", "sdk"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve(), args.sdk.resolve())
