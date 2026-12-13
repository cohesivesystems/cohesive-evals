"""Seed one change in a private source copy per checkpoint, without changing the oracle."""

from cohesive_evals.errors import AdapterError

TARGET = {1: "MV-02", 2: "MV-04", 3: "MV-07", 4: "MV-09", 5: "MV-12", 6: "MV-15"}


def replace(source, old, new):
    """Reject missing or ambiguous mutation sites before attempting qualification."""
    if source.count(old) != 1:
        raise AdapterError("configuration", f"Expected one occurrence of {old!r}")
    return source.replace(old, new)


def seed(source, variant, stage):
    """Return the defective reference for this stage and variant."""
    sdk = variant == "Cohesive"
    if stage == 1:
        site = "load_id=any($1) limit 101" if sdk else "order by seq,id limit 101"
        return replace(source, site, site.replace("limit 101", "limit 1"))
    if stage == 2:
        if sdk:
            return replace(source, "Stops.OrderBy", "Stops.Where(s => s.FacilityName != null).OrderBy")
        return replace(source, "byLoad[pair.Key].Select", "byLoad[pair.Key].Where(s => names.ContainsKey(s.FacilityId)).Select")
    if stage == 3:
        if sdk:
            return replace(source, "view.ApplyAsync(before, after)",
                           "view.ApplyAsync(after is Stop ? null : before, after)")
        return replace(source, "new[] { before, after }", "new[] { after ?? before }")
    if stage == 4:
        if not sdk:
            return replace(source, "await Replace(scope, ids);\n            cursor = ids[^1];\n        }",
                           "await Replace(scope, ids);\n            return;\n        }")
        # The adapter owns its reverse cursor. Truncate the view's reverse lookup to
        # the first page before delivery to model the same missed owners externally.
        source = replace(source, "readonly PostgresRootedView", """
    readonly Func<string, Task> truncate;
    readonly PostgresRootedView""")
        source = replace(source, "var sources =", '''
        truncate = key =>
        {
            var cmd = new NpgsqlCommand("""
                delete from cohesive_root_dependencies d using cohesive_root_generations g
                where g.id=d.scope and g.name=$1 and d.lookup=$2 and d.root in (
                    select root from cohesive_root_dependencies where scope=g.id and lookup=$2
                    order by root offset $3)
                """, sql);
            cmd.Parameters.AddWithValue(name);
            cmd.Parameters.AddWithValue(key);
            cmd.Parameters.AddWithValue(size);
            return cmd.ExecuteNonQueryAsync();
        };
        var sources =''')
        source = replace(source, "public Task ApplyAsync", "public async Task ApplyAsync")
        return replace(source, "=> view.ApplyAsync(before, after);", """
    {
        if ((after ?? before) is Facility f)
            await truncate(f.Id);
        await view.ApplyAsync(before, after);
    }""")
    if stage == 5:
        if sdk:
            # The provider runs ahead of the adapter's atomic page write.
            return replace(source, "await using var query = new NpgsqlCommand(\n", """
            var early = new NpgsqlCommand(
                "update cohesive_root_generations set last_root=$1 where name=$2 and last_root is not null", sql);
            early.Parameters.AddWithValue(ids[^1]);
            early.Parameters.AddWithValue(name);
            await early.ExecuteNonQueryAsync(ct);
            await using var query = new NpgsqlCommand(\n""")
        advance = 'await Command("update builds set last_root=$2 where id=$1", scope, cursor).ExecuteNonQueryAsync();'
        source = replace(source, advance, "")
        return replace(source, "await using var page =", advance.replace("scope, cursor", "scope, ids[^1]")
                       + "\n            await using var page =")
    if stage == 6:
        if sdk:
            return replace(source, "=> view.ApplyAsync(before, after);",
                           "=> before is Carrier && after is Carrier ? Task.CompletedTask : view.ApplyAsync(before, after);")
        return replace(source, "case Carrier c:", "case Carrier c:\n                if (before != null && after != null) break;")
    raise ValueError(stage)
