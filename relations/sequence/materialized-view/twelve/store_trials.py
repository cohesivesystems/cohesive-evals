"""Cross two ready-input schedules with three document payloads on verified skewed stores."""
import argparse
import json
from pathlib import Path
import shutil

from client_costs import summarize
from fanout_trials import schedule
from skew_tail import BUILDS, admit, idle, response, ticks, worker
from store_profile import (HERE, capture, containers, pilot, read_json, run, sha, stage,
                           substitute, verification_run)

TRIALS = ("control", "early", "flat", "early-flat", "strings", "early-strings")
ROUNDS = 12
SELECTS = (
    "select $1, root, body from jsonb_to_recordset($2::jsonb) d(root text, body jsonb)",
    "select $1, root, body from rows from (unnest($2::text[]), jsonb_array_elements($3::jsonb)) d(root, body)",
    "select $1, root, body::jsonb from unnest($2::text[], $3::text[]) d(root, body)",
)


def prepare(output, builds, clients, sdk, baseline):
    """Change only the first ready group and the parameter representation in disposable copies."""
    stage(output, builds, clients, sdk, baseline)
    root = output / baseline["revision"] / "src"
    relations = root / "Cohesive.Relations"
    substitute(relations / "StoreTimeline.cs",
               ("static bool active;", """static bool active;
    public static int Variant;
    public static int Deferred;"""))
    # Leave terminal SQL inputs for the wave that also reads MongoDB. No additional
    # connection is opened and no dependent key is read before admission.
    substitute(relations / "Authoring/RootedPage.cs",
               ("var groups = pending.Where(t => inputs.ContainsKey(t.From))", """var ready = pending.Where(t => inputs.ContainsKey(t.From));
            if ((StoreTimeline.Variant & 1) == 1 && inputs.Count == 1)
            {
                var parents = ready.Where(t => pending.Any(child => child.From == t.Result)).ToArray();
                if (parents.Length > 0)
                {
                    StoreTimeline.Deferred += ready.Count() - parents.Length;
                    ready = parents;
                }
            }
            var groups = ready"""))
    adapter = root / "adapters/Cohesive.Adapters.Postgres/PostgresRootedView.cs"
    substitute(adapter,
               ("var json = JsonSerializer.Serialize(present.Select(root => new { root, body = bodies.GetValueOrDefault(root) }));",
                """var format = StoreTimeline.Variant / 2;
        var keys = format == 0 ? null : present.ToArray();
        object data = format switch
        {
            0 => JsonSerializer.Serialize(present.Select(root => new { root, body = bodies.GetValueOrDefault(root) })),
            1 => JsonSerializer.Serialize(keys!.Select(key => bodies.GetValueOrDefault(key))),
            2 => keys!.Select(key => JsonSerializer.Serialize(bodies.GetValueOrDefault(key))).ToArray(),
            _ => throw new InvalidOperationException()
        };"""),
               ('Add(batch, $"""\n            insert into {store}.{Documents}', '''var select = format switch
        {
            0 => "''' + SELECTS[0] + '''",
            1 => "''' + SELECTS[1] + '''",
            _ => "''' + SELECTS[2] + '''"
        };
        Add(batch, $"""
            insert into {store}.{Documents}'''),
               (SELECTS[0] + '\n            {conflict}', '{select}\n            {conflict}'),
               ('""", generation, json);', '""", format == 0 ? new object[] { generation, data } : new object[] { generation, keys!, data });'))
    folder = output / "build-compiled"
    substitute(folder / "scorer/Program.cs",
               ("int cycles = 40;", f"int cycles = {2 * len(TRIALS) * ROUNDS};"),
               ('if (Console.ReadLine() != "run")', '''var settings = Console.ReadLine()!.Split(' ');
    StoreTimeline.Variant = int.Parse(settings[1]);
    if (settings[0] != "run")'''),
               ("pageIndex = cycle % width;", "pageIndex = int.Parse(settings[2]);"),
               ('if (args[2].StartsWith("skew1")) pageIndex = width - 1 - pageIndex;', ""),
               ('StoreTimeline.Start(mode == "busy");', 'StoreTimeline.Deferred = 0; StoreTimeline.Start(mode == "busy");'),
               ("items, phases, stores, server = mode == \"busy\" ? costs : null, costs",
                "items, phases, stores, deferred = StoreTimeline.Deferred, variant = StoreTimeline.Variant, costs"))
    run("dotnet", "build", "-c", "Release", "--no-restore", "-p:Variant=Cohesive", cwd=folder)
    hashes = {}
    for name in ("LoadSearch.dll", "Cohesive.Relations.dll", "Cohesive.Adapters.Postgres.dll"):
        path = output / "compiled" / name
        shutil.copy(folder / "bin/Release/net10.0" / name, path)
        hashes[name] = sha(path)
    return hashes


def record(sample, variant, size, statements):
    """Check the actual write query, affected count and deferred edges before normalizing SQL IDs."""
    pages = (sample["roots"] + size - 1) // size
    if (sample["page"] != size or sample["variant"] != variant or "fallback" in sample["phases"]
            or sample["deferred"] != (variant % 2) * 3 * pages):
        raise pilot.VerdictError("schedule", "Unexpected variant, deferred count or fallback")
    if sample["mode"] != "rebuild":
        expected = statements[16].replace(SELECTS[0], SELECTS[variant // 2])
        writes = [c for c in sample["costs"]
                  if c["query"].replace("cohesive_root_source_documents", "cohesive_root_documents") == expected]
        if len(writes) != 1 or writes[0]["calls"] != pages or writes[0]["rows"] != sample["roots"]:
            raise pilot.VerdictError("upsert", "Missing or partial document write")
        write = writes[0]
        sample["upsert"] = {k: v for k, v in write.items() if k != "query"}
        write["query"] = statements[16]
    summarize(sample, statements)


def measure(output, builds, clients, sdk):
    """Rotate twelve positions and reverse the complete schedule on a second fresh fixture."""
    prior = read_json(HERE / "fanout-pages.json")
    baseline = prior["conditions"]
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "storetrials", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        hosts = prepare(output, builds, clients, sdk, baseline)
        runs = []
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database image")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread pool override")
            for batch in range(2):
                name = f"skewstores{batch}"
                order = list(schedule(TRIALS, ROUNDS))
                if batch:
                    order.reverse()
                with worker(client, session, "27017", output / "compiled", name, True) as process:
                    for step, (variant, index) in enumerate([(0, 0)] * BUILDS + order):
                        session.condition = f"{name}-{step}-{TRIALS[variant]}"
                        windows = admit() if step >= BUILDS else []
                        start = ticks()
                        print("run", variant, index, file=process.stdin, flush=True)
                        samples = json.loads(response(process, session.condition))
                        available = idle(start, ticks())
                        size = 50 if step < BUILDS else (400, 800)[index]
                        for sample in samples:
                            record(sample, variant, size, statements)
                        runs.append(dict(batch=batch, step=step, variant=TRIALS[variant],
                                         idle=available, windows=windows, samples=samples))
                        print(session.condition, size, available, round(samples[-1]["ms"], 2), flush=True)
                    if process.wait(timeout=30):
                        raise ValueError("Verifier failed")
        paths = ("store_trials.py", "fanout_trials.py", *read_json(HERE / "store-profile.json")["conditions"]["inputs"])
        session.report(dict(revision=baseline["revision"], hosts=hosts, runs=runs, selects=SELECTS,
                            linuxImageId=baseline["linuxImageId"], mongoImageId=image,
                            inputs={p: sha(HERE / p) for p in paths}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "clients", "sdk"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve(), args.sdk.resolve())
