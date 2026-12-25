// Only compiled into the private stage-four negative control. Mirror the
// SDK fixture's truncate-owners fault against the Rust storage layout.
static class TruncateOwners
{
    public static async Task Inject(NpgsqlConnection db, string name, string key, int size)
    {
        using var cmd = new NpgsqlCommand("""
            with excess as (
                select d.scope,d.root from cohesive_paged_dependencies d
                join cohesive_paged_generations g on d.scope=g.id
                where g.name=$1 and g.last_root is null and d.input_id='facilities' and d.lookup=$2
                order by d.root offset $3
            )
            delete from cohesive_paged_dependencies d using excess e
            where d.scope=e.scope and d.input_id='facilities' and d.lookup=$2 and d.root=e.root
            returning d.root
            """, db);
        cmd.Parameters.AddWithValue(name);
        cmd.Parameters.AddWithValue(key);
        cmd.Parameters.AddWithValue(size);
        await using var rows = await cmd.ExecuteReaderAsync();
        var removed = new List<string>();
        while (await rows.ReadAsync()) removed.Add(rows.GetString(0));
        if (removed.Count > 0)
            File.AppendAllText("pages.jsonl", JsonSerializer.Serialize(new
            {
                truncated = removed.Order(StringComparer.Ordinal)
            }) + "\n");
    }
}
