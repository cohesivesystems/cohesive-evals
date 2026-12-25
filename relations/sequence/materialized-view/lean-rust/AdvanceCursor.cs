// Compiled only into the private negative control. Mirror the SDK fixture's
// advance-cursor fault after a real second-page failure, before verification.
static class AdvanceCursor
{
    public static async Task Inject(NpgsqlConnection db, string name, int size)
    {
        using var cmd = new NpgsqlCommand("""
            with boundary as (
                select array_agg(id order by id) as ids from
                    (select id from loads order by id limit 2*$2) first_two
            )
            update cohesive_paged_generations g set last_root=b.ids[2*$2]
            from boundary b where g.name=$1 and g.last_root=b.ids[$2]
              and b.ids[2*$2] > g.last_root
            """, db);
        cmd.Parameters.AddWithValue(name);
        cmd.Parameters.AddWithValue(size);
        if (await cmd.ExecuteNonQueryAsync() != 1)
            throw new InvalidOperationException("Expected one pending generation with a complete first page");
    }
}
