using Microsoft.Data.Sqlite;

namespace LoadSearch.Application;

public sealed record LoadEdit(string Id, string DispatchLane, string? DispatchNote);
internal sealed record StoredLoadEdit(string Id, string DispatchLane);

/// <summary>Applies the mapped edit to an existing load in the operations database.</summary>
public sealed class DatabaseLoadEditor(string operationsPath)
{
    /// <summary>Returns false when the load does not exist.</summary>
    public async Task<bool> EditAsync(LoadEdit edit, CancellationToken cancellation = default)
    {
        var stored = await LoadEditMapping.MapAsync(edit, cancellation);
        await using var connection = new SqliteConnection(new SqliteConnectionStringBuilder
        {
            DataSource = operationsPath,
            Mode = SqliteOpenMode.ReadWrite,
            Pooling = false
        }.ToString());
        await connection.OpenAsync(cancellation);
        await using var command = connection.CreateCommand();
        command.CommandText = "UPDATE loads SET lane = $lane WHERE id = $id";
        command.Parameters.AddWithValue("$id", stored.Id);
        command.Parameters.AddWithValue("$lane", stored.DispatchLane);
        return await command.ExecuteNonQueryAsync(cancellation) == 1;
    }
}
