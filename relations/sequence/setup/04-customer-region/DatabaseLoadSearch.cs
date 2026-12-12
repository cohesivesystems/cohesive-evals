using Microsoft.Data.Sqlite;

namespace LoadSearch.Application;

/// <summary>Reads the two data sources for a Load Search invocation.</summary>
public sealed class DatabaseLoadSearch(string operationsPath, string customersPath)
{
    /// <summary>Reads the current snapshots and delegates to the existing search.</summary>
    public LoadSearchOutcome Search(string? region = null) =>
        new LoadSearchService().Execute(ReadInput());

    LoadSearchInput ReadInput()
    {
        using var operations = Open(operationsPath);
        using var operationsRead = operations.BeginTransaction(deferred: true);
        var loads = Read(operations, operationsRead,
            "SELECT id, customer_id, equipment_id FROM loads ORDER BY ordinal, id",
            row => new Load
            {
                Id = row.GetString(0),
                CustomerId = row.IsDBNull(1) ? null! : row.GetString(1),
                EquipmentId = row.IsDBNull(2) ? null : row.GetString(2)
            });
        var equipment = Read(operations, operationsRead, "SELECT id, number, type FROM equipment",
            row => new Equipment
            {
                Id = row.GetString(0),
                Number = row.GetString(1),
                EquipmentType = row.IsDBNull(2) ? null : row.GetString(2)
            });
        var stops = Read(operations, operationsRead, "SELECT id, load_id, sequence FROM stops ORDER BY ordinal",
            row => new Stop(row.GetString(0), row.GetString(1), row.GetInt32(2)));
        operationsRead.Commit();

        using var customerDatabase = Open(customersPath);
        var customers = Read(customerDatabase, null, "SELECT id, name, region FROM customers",
            row => new Customer
            {
                Id = row.GetString(0),
                Name = row.GetString(1),
                Region = row.IsDBNull(2) ? null : row.GetString(2)
            });
        return new(loads, customers, equipment) { Stops = stops };
    }

    static SqliteConnection Open(string path)
    {
        var connection = new SqliteConnection(new SqliteConnectionStringBuilder
        {
            DataSource = path,
            Mode = SqliteOpenMode.ReadOnly,
            Pooling = false
        }.ToString());
        try
        {
            connection.Open();
            return connection;
        }
        catch
        {
            connection.Dispose();
            throw;
        }
    }

    static List<T> Read<T>(SqliteConnection connection, SqliteTransaction? transaction,
        string sql, Func<SqliteDataReader, T> materialize)
    {
        using var command = connection.CreateCommand();
        command.Transaction = transaction;
        command.CommandText = sql;
        using var reader = command.ExecuteReader();
        List<T> rows = [];
        while (reader.Read())
            rows.Add(materialize(reader));
        return rows;
    }
}
