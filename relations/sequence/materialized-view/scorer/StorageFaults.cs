// These controls deliberately corrupt the private disposable database through the fixture session.
// The SDK reference is byte-identical to its passing build. No application behavior is simulated.
sealed partial class Suite
{
    async Task TruncateOwners(string key)
    {
        await using var command = Sql("""
            delete from cohesive_root_dependencies d using cohesive_root_generations g
            where g.id=d.scope and g.name=$1 and g.last_root is null and d.lookup=$2 and d.root in (
                select root from cohesive_root_dependencies
                where scope=g.id and input_id=d.input_id and lookup=$2 order by root offset $3)
            """);
        command.Parameters.AddWithValue(name);
        command.Parameters.AddWithValue(key);
        command.Parameters.AddWithValue(size);
        await command.ExecuteNonQueryAsync();
    }

    async Task AdvanceCursor()
    {
        // Model a cursor that survived the rolled-back page by skipping to the last attempted root.
        await using var command = Sql("""
            update cohesive_root_generations g set last_root=(
                select max(id) from (select id from loads where id>g.last_root order by id limit $2) page)
            where g.name=$1 and g.last_root is not null
            """);
        command.Parameters.AddWithValue(name);
        command.Parameters.AddWithValue(size);
        await command.ExecuteNonQueryAsync();
    }
}
