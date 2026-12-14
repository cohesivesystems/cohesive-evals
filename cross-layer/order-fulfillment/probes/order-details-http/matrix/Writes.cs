using Cohesive.Prelude;
using Cohesive.Storage;
using Npgsql;
using NpgsqlTypes;

sealed class Writes(NpgsqlDataSource db, Reads reads)
{
    readonly IEntityRepository<Stock> repository = reads.Storage.Repository(reads.Inventory);
    readonly OperationContext context = OperationContext.Create();
    string token = "";

    public async Task Reset()
    {
        await using var cmd = db.CreateCommand("""
            TRUNCATE stock;
            INSERT INTO stock VALUES ('a','local',0,0),('b','local',0,0) RETURNING xmin
            """);
        token = ((uint)(await cmd.ExecuteScalarAsync())!).ToString();
    }

    public async Task<string> Write(bool sdk, string name, int i)
    {
        var item = new Stock(name == "insert" ? $"sku-{i}" : "a", "local", i);
        if (name == "transaction")
            return await Pair(sdk, item, new("b", "local", -i), null);
        var fence = name == "optimistic" ? token : null;
        if (sdk)
        {
            var result = await repository.Upsert(context, item, fence == null ? null : new EntityConcurrencyToken(fence));
            token = result.ConcurrencyToken.Value;
        }
        else
        {
            await using var connection = await db.OpenConnectionAsync();
            token = await Save(connection, null, item, fence);
        }
        return token;
    }

    async Task<string> Pair(bool sdk, Stock first, Stock second, string? secondToken)
    {
        if (sdk)
        {
            EntityBatchWriteRequest<Stock> request = new(
                [new(first), new(second, secondToken is null ? null : new EntityConcurrencyToken(secondToken))],
                EntityBatchAtomicity.AllOrNothing);
            var result = await repository.UpsertBatch(context, request);
            return result[0].ConcurrencyToken.Value;
        }
        await using var connection = await db.OpenConnectionAsync();
        await using var transaction = await connection.BeginTransactionAsync();
        var resultToken = await Save(connection, transaction, first, null);
        await Save(connection, transaction, second, secondToken);
        await transaction.CommitAsync();
        return resultToken;
    }

    static async Task<string> Save(NpgsqlConnection connection, NpgsqlTransaction? tx, Stock item, string? fence)
    {
        const string upsert = """
            INSERT INTO stock (id,tenant,units,observation_version) VALUES ($1,$2,$3,$4)
            ON CONFLICT (tenant,id) DO UPDATE SET units=excluded.units,observation_version=excluded.observation_version
            RETURNING xmin
            """;
        const string replace = """
            UPDATE stock SET id=$1,tenant=$2,units=$3,observation_version=$4
            WHERE id=$1 AND tenant=$2 AND xmin=$5 RETURNING xmin
            """;
        await using var cmd = new NpgsqlCommand(fence is null ? upsert : replace, connection, tx);
        cmd.Parameters.AddWithValue(item.Id);
        cmd.Parameters.AddWithValue(item.Tenant);
        cmd.Parameters.AddWithValue(item.Units);
        cmd.Parameters.AddWithValue(0L);
        if (fence is not null) cmd.Parameters.AddWithValue(NpgsqlDbType.Xid, uint.Parse(fence));
        return await cmd.ExecuteScalarAsync() is uint id ? id.ToString()
            : throw new ObservationConcurrencyConflictException("Stale token");
    }

    public async Task CheckRollback(bool sdk)
    {
        await Reset();
        await Write(sdk, "optimistic", 1);
        string stale = token;
        await Write(sdk, "optimistic", 2);
        try
        {
            await Pair(sdk, new("b", "local", 123), new("a", "local", 123), stale);
            throw new InvalidDataException("Stale transaction committed");
        }
        catch (ObservationConcurrencyConflictException)
        {
            await Verify("optimistic", 2, token);
        }
    }

    // Read all persisted values independently, including both sides of every committed pair.
    public async Task Verify(string name, int count, string last)
    {
        await using var cmd = db.CreateCommand("SELECT id,tenant,units,observation_version,xmin FROM stock");
        await using var reader = await cmd.ExecuteReaderAsync();
        var expected = new Dictionary<string, int>
        {
            ["a"] = name == "insert" ? 0 : count,
            ["b"] = name == "transaction" ? -count : 0
        };
        if (name == "insert")
            for (int i = 1; i <= count; i++) expected.Add($"sku-{i}", i);
        while (await reader.ReadAsync())
        {
            var id = reader.GetString(0);
            if (!expected.Remove(id, out var units) || reader.GetString(1) != "local" ||
                reader.GetInt32(2) != units || reader.GetInt64(3) != 0 ||
                ((units == count || units == -count) && reader.GetFieldValue<uint>(4).ToString() != last))
                throw new InvalidDataException($"Wrong persisted {name} row {id}");
        }
        if (expected.Count != 0) throw new InvalidDataException($"Incomplete {name}");
    }
}
