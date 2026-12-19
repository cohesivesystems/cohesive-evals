"""Profile the database boundaries of verified high-fanout updates with both original clients."""
import argparse
from pathlib import Path
import shutil

from fanout_profile import (ARMS, CYCLES, HERE, capture, containers, instrument, pair, pilot, read_json,
                            run, sha, substitute, verification_run)


def sdk_spans(root, folder):
    """Measure SDK root reloads, batched SQL, concurrent MongoDB, cursor and persistence calls."""
    shutil.copy(HERE / "StoreTimeline.cs", root / "src/Cohesive.Relations")
    adapter = root / "src/adapters/Cohesive.Adapters.Postgres"
    substitute(adapter / "PostgresRootedTables.cs",
               ("await using var batch = new NpgsqlBatch(sql);", """using var span = StoreTimeline.Measure("sql.tables");
        await using var batch = new NpgsqlBatch(sql);"""))
    substitute(adapter / "PostgresRootedView.cs",
               ('LinuxPhases.Enter("source"); var roots =', '''LinuxPhases.Enter("source");
        using var span = StoreTimeline.Measure("sql.roots");
        var roots ='''),
               ("await using (var page = direct is null", '''using (StoreTimeline.Measure("reverse"))
            await using (var page = direct is null'''),
               ('LinuxPhases.Enter("write"); await batch.ExecuteNonQueryAsync(ct);', '''LinuxPhases.Enter("write");
        using (StoreTimeline.Measure("upsert")) await batch.ExecuteNonQueryAsync(ct);'''),
               ("var count = await ApplyInTransactionAsync(transaction, before, after, ct);\n        await transaction.CommitAsync(ct);",
                '''var count = await ApplyInTransactionAsync(transaction, before, after, ct);
        using (StoreTimeline.Measure("commit")) await transaction.CommitAsync(ct);'''))
    substitute(folder / "references/Cohesive.cs",
               ("=> async (ids, take, ct) => (await", '''=> async (ids, take, ct) =>
            {
                using var span = StoreTimeline.Measure("mongo." + collection);
                return (await'''),
               ("ToListAsync(ct)).ToArray();", "ToListAsync(ct)).ToArray();\n            };"))


def conventional_spans(folder):
    """Measure the joined root read, ordered child reads, parallel name reads and both writes."""
    shutil.copy(HERE / "StoreTimeline.cs", folder / "scorer")
    substitute(folder / "references/Conventional.cs",
               ("await change.CommitAsync();", 'using (StoreTimeline.Measure("commit")) await change.CommitAsync();'),
               ("var ids = await Keys(query, key, cursor, size);", '''string[] ids;
            using (StoreTimeline.Measure("reverse")) ids = await Keys(query, key, cursor, size);'''),
               ("var ids = keys.OfType<string>()", '''using var span = StoreTimeline.Measure("mongo." + collection);
        var ids = keys.OfType<string>()'''),
               ("await using (var rows = await Command(roots,", '''using (StoreTimeline.Measure("sql.roots"))
        await using (var rows = await Command(roots,'''),
               ('var stops = await Children($"""', '''List<Stop> stops;
        using (StoreTimeline.Measure("sql.stops")) stops = await Children($"""'''),
               ("ReadItems(string table) =>", '''ReadItems(string table)
        {
            using var span = StoreTimeline.Measure("sql." + table);
            return'''),
               (".ToLookup(x => x.Owner, x => x.Value);", ".ToLookup(x => x.Owner, x => x.Value);\n        }"),
               ('await Command("delete from documents where scope=$1 and root=any($2)"',
                'using (StoreTimeline.Measure("delete")) await Command("delete from documents where scope=$1 and root=any($2)"'),
               ('await Command("""\n            insert into documents', '''using (StoreTimeline.Measure("insert")) await Command("""
            insert into documents'''))


def stage(output, builds, clients, sdk, baseline):
    """Extend the original phase builds without changing the page schedule or verifier."""
    instrument(output, builds, clients, sdk, baseline)
    hosts = {}
    for arm, variant in zip(ARMS, ("Conventional", "Cohesive"), strict=True):
        folder = output / ("build-" + arm)
        if arm == "compiled":
            sdk_spans(output / baseline["revision"], folder)
        else:
            conventional_spans(folder)
        substitute(folder / "scorer/RebuildCosts.cs",
                   ("wal_bytes::bigint", "wal_bytes::bigint, shared_blks_hit, shared_blks_read, shared_blks_dirtied"),
                   ("walBytes = reader.GetInt64(5)", """walBytes = reader.GetInt64(5), hits = reader.GetInt64(6),
                reads = reader.GetInt64(7), dirtied = reader.GetInt64(8)"""))
        substitute(folder / "scorer/Program.cs",
                   ("LinuxPhases.Start();", 'StoreTimeline.Start(mode == "busy"); LinuxPhases.Start();'),
                   ("var phases = LinuxPhases.Finish();", "var phases = LinuxPhases.Finish(); var stores = StoreTimeline.Finish();"),
                   ("items, phases, costs", 'items, phases, stores, server = mode == "busy" ? costs : null, costs'))
        run("dotnet", "build", "-c", "Release", "--no-restore", "-p:Variant=" + variant, cwd=folder)
        hosts[arm] = {}
        for name in ("LoadSearch.dll", "Cohesive.Relations.dll", "Cohesive.Adapters.Postgres.dll"):
            target = output / arm / name
            if target.exists():
                shutil.copy(folder / "bin/Release/net10.0" / name, target)
                hosts[arm][name] = sha(target)
    return hosts


def measure(output, builds, clients, sdk):
    """Repeat both orders and retain server statement evidence beside overlapping driver spans."""
    prior = read_json(HERE / "fanout-pages.json")
    baseline = prior["conditions"]
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "storeprofile", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        hosts = stage(output, builds, clients, sdk, baseline)
        runs = []
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database image")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread pool override")
            for batch in range(2):
                runs.extend(pair(session, client, batch, statements, CYCLES))
        for row in runs:
            for result in row["results"].values():
                for sample in result["samples"]:
                    if sample["mode"] != "busy":
                        del sample["stores"], sample["server"]
                        continue
                    for cost in sample["server"]:
                        sql = cost.pop("query").replace("cohesive_root_source_documents", "cohesive_root_documents")
                        cost["statement"] = statements.index(sql)
        paths = ("store_profile.py", "StoreTimeline.cs", *read_json(HERE / "fanout-profile.json")["conditions"]["inputs"])
        session.report(dict(revision=baseline["revision"], hosts=hosts, runs=runs,
                            linuxImageId=baseline["linuxImageId"], mongoImageId=image,
                            inputs={p: sha(HERE / p) for p in paths}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "clients", "sdk"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve(), args.sdk.resolve())
