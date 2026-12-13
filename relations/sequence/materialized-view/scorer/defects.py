"""Mutate private application copies or request a separately labeled storage self-check."""

from pathlib import Path

from cohesive_evals.errors import AdapterError
from cohesive_evals.evidence import read_json

CHECKS = read_json(Path(__file__).with_name("obligations.json"))


def targets():
    """Require unique IDs and one qualification target per stage."""
    result = {}
    ids = {entry["id"] for entry in CHECKS.values()}
    if len(ids) != len(CHECKS):
        raise AdapterError("configuration", "Duplicate obligation ID")
    for stage in sorted({entry["stage"] for entry in CHECKS.values()}):
        entries = [entry for entry in CHECKS.values() if entry["stage"] == stage and entry.get("target")]
        if len(entries) != 1:
            raise AdapterError("configuration", f"Stage {stage} needs one qualification target")
        result[stage] = entries[0]
    return result


TARGET = targets()


def storage_fault(variant, stage):
    """Only SDK-owned maintenance requires an external intervention."""
    if variant == "Cohesive":
        return TARGET[stage].get("storageFault")
    return None


def replace(source, old, new):
    """Reject missing or ambiguous mutation sites before attempting qualification."""
    if source.count(old) != 1:
        raise AdapterError("configuration", f"Expected one occurrence of {old!r}")
    return source.replace(old, new)


def seed(source, variant, stage):
    """Return the application source for a negative control. Storage checks leave it intact."""
    if storage_fault(variant, stage):
        return source
    sdk = variant == "Cohesive"
    if stage == 1:
        if sdk:
            # Deliberately opt out of the bounded binder and return only the first joined row.
            return replace(source, '.Table<Stop>("stops", s => s.LoadId)', '''
            .Bind<Stop>(async (ids, take, ct) =>
            {
                await using var cmd = new NpgsqlCommand(
                    "select id,load_id,sequence,facility_id from stops where load_id=any($1) order by sequence,id limit 1", sql);
                cmd.Parameters.AddWithValue(ids.ToArray());
                await using var rows = await cmd.ExecuteReaderAsync(ct);
                return await rows.ReadAsync(ct)
                    ? [new Stop(rows.GetString(0), rows.GetString(1), rows.GetInt32(2), rows.GetString(3))] : [];
            })''')
        return replace(source, "order by sequence,id limit 101", "order by sequence,id limit 1")
    if stage == 2:
        if sdk:
            return replace(source, "public Task<Document?> GetAsync(string id) => view.GetAsync(id);", """
    public async Task<Document?> GetAsync(string id) =>
        await view.GetAsync(id) is { } doc
            ? doc with { Stops = doc.Stops.Where(s => s.FacilityName != null).ToArray() } : null;""")
        return replace(source, "byLoad[pair.Key].Select",
                       "byLoad[pair.Key].Where(s => names.ContainsKey(s.FacilityId)).Select")
    if stage == 3:
        if sdk:
            return replace(source, "view.ApplyAsync(before, after)",
                           "view.ApplyAsync(after is Stop ? null : before, after)")
        return replace(source, "new[] { before, after }", "new[] { after ?? before }")
    if stage == 4:
        return replace(source, "await Replace(scope, ids);\n            cursor = ids[^1];\n        }",
                       "await Replace(scope, ids);\n            return;\n        }")
    if stage == 5:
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
