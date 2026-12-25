"""Make one matched reference pair from the first accepted stage 18 finals."""
from cohesive_evals.evidence import read_json, sha
from visibility import replace


def starter(matched, slot):
    """Select a sealed, passing first-repeat final for the given stack and trial."""
    root = matched/"editions/results"
    name = f"{slot['arm']}-{slot['trial']}-1"
    row, = [r for r in read_json(root/"results.json")["runs"] if r["name"] == name]
    path = root/(name+"-final.cs")
    grade = row["final"]
    if grade["source"] != sha(path) or grade["kind"] != "passed" or grade["passed"] != 58 or not grade["reopened"]:
        raise ValueError(name)
    return path


# Both adapters use the same SQL semantics. The oracle enumerates owners independently.
OWNERS = """select distinct l.id as root from stops s join loads l on l.id=s.load_id
                    join jsonb_to_recordset($1::jsonb) as v(label text, since bigint)
                      on s.dispatch_label_id=v.label and s.dispatch_at>=v.since
                    where not s.route_hidden and not exists (
                        select 1 from dispatch_names n where n.label_id=v.label
                        and n.effective_from>v.since and n.effective_from<=s.dispatch_at)"""
LOOKUP = """select n.name from dispatch_names n
                    where n.label_id=s.dispatch_label_id and n.effective_from<=s.dispatch_at
                    order by n.effective_from desc limit 1"""

APPLY = '''    public async Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        if ((after ?? before) is not DispatchName)
        {
            await ((IMaterializedView<RouteDocument>)view).ApplyAsync(before, after);
            return;
        }
        var images = new object?[] { before, after }.OfType<DispatchName>()
            .Select(n => new { label = n.LabelId, since = n.EffectiveFrom });
        await using var tx = await sql.BeginTransactionAsync();
        _ = await view.GetAsync("");
        var cursor = "";
        while (true)
        {
            await using var cmd = new NpgsqlCommand("""
                select root from (
                    @OWNERS
                ) owners where root>$2 order by root limit $3
                """, sql, tx);
            cmd.Parameters.AddWithValue(System.Text.Json.JsonSerializer.Serialize(images));
            cmd.Parameters.AddWithValue(cursor);
            cmd.Parameters.AddWithValue(size);
            var batch = new List<(Load?, Load?)>();
            await using (var rows = await cmd.ExecuteReaderAsync())
                while (await rows.ReadAsync())
                {
                    cursor = rows.GetString(0);
                    batch.Add((null, new Load(cursor, "", null, null, null)));
                }
            if (batch.Count == 0) break;
            await view.ApplyBatchInTransactionAsync<Load>(tx, batch);
        }
        await tx.CommitAsync();
    }'''.replace("@OWNERS", OWNERS)


def adapt(source, arm):
    """Apply exact reference edits, rejecting drift in the reviewed starter."""
    if arm == "Cohesive":
        head, marker, route = source.partition("public sealed class RouteSearch")
        route = replace(route, "IMaterializedView<RouteDocument>", "PostgresRootedView<Load, RouteDocument>")
        route = replace(route, "    public Task InitializeAsync() => view.InitializeAsync();", '''    public async Task InitializeAsync()
    {
        await using var cmd = new NpgsqlCommand("""
            create or replace view route_dispatch_winners as
            select s.id, w.name from stops s join lateral (
                @LOOKUP
            ) w on true where not s.route_hidden
            """, sql);
        await cmd.ExecuteNonQueryAsync();
        await view.InitializeAsync();
    }'''.replace("@LOOKUP", LOOKUP))
        route = replace(route, "    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);", APPLY)
        source = head + marker + route
        edits = [
            ("public static IMaterializedView<RouteDocument> OpenRoute", """public sealed record Winner(string Id, string Name);

    public static PostgresRootedView<Load, RouteDocument> OpenRoute"""),
            ('.Input<LabelEdition>("label_editions")', '.Input<LabelEdition>("label_editions")\n            .Input<Winner>("route_dispatch_winners")'),
            ("            var labels = stops.Optional", """            var winner = stops.Optional<Winner>(s => s.Id);
            var labels = stops.Optional"""),
            ("editions.Row.Name ??", "winner.Row.Name ?? editions.Row.Name ??")]
    else:
        edits = [
            ("is DispatchLabel or LabelEdition\n", "is DispatchLabel or LabelEdition or DispatchName\n"),
            ("or DispatchLabel or LabelEdition)", "or DispatchLabel or LabelEdition or DispatchName)"),
            ("or DispatchLabel or LabelEdition:", "or DispatchLabel or LabelEdition or DispatchName:"),
            ('",s.dispatch_label_id" : "";', '''",s.dispatch_label_id,w.name" : "";
        var history = useRouteVisibility ? """
            left join lateral (
                @LOOKUP
            ) w on true
            """ : "";'''.replace("@LOOKUP", LOOKUP)),
            ("from stops s\n            where s.load_id=any($1)", "from stops s {history}\n            where s.load_id=any($1)"),
            ("LabelId:useRouteVisibility ?", "Winner:useRouteVisibility ? r[5] as string : null,\n                  LabelId:useRouteVisibility ?"),
            ("            VisitName(s.Edition,", "            s.Winner ?? VisitName(s.Edition,"),
            ("            case LabelEdition when", '''            case DispatchName when useRouteVisibility:
                query = """
                    @OWNERS
                    """;
                args = [JsonSerializer.Serialize(images.OfType<DispatchName>()
                    .Select(n => new { label = n.LabelId, since = n.EffectiveFrom }))];
                break;
            case LabelEdition when'''.replace("@OWNERS", OWNERS))]
    for old, new in edits:
        source = replace(source, old, new)
    return source
