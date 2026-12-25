# Server error at the Npgsql auto-prepare boundary

A negative test initially failed when the second call supplied a zero divisor. Npgsql 10.0.3 reported SQLSTATE 22012 on that call as expected, then raised `Received unexpected backend message DataRow` on the next valid read. Replacing just the failed command gave the same outcome.

A standalone control reproduced this **without Cohesive** on PostgreSQL 17.10. Each row below uses a new data source with `Max Auto Prepare=4` and `Auto Prepare Min Usages=2`, one connection and five sequential calls. Each call binds a fresh text key and a nonzero integer divisor except at the indicated index. The two treatments differ only in whether they reuse the command and parameters.

| Zero divisor on call | New command every call | Reuse command and parameters |
| --- | --- | --- |
| 1, before auto-prepare | Next four reads succeeded | Next four reads succeeded |
| 2, first auto-prepare | Next read failed with unexpected DataRow | Next read failed with unexpected DataRow |
| 3, already prepared | Next two reads succeeded | Next two reads succeeded |

See the [six observed sequences](provider.txt). This qualifies one error on one provider version. The successful 32-client batches contained no such errors. Session users should finish outstanding reads and dispose the session on provider failure. The SDK does not automatically retry statements. The [native regression test](https://github.com/cohesivesystems/cohesive/blob/d5321f3541d78002f1ee310830c09af0447666d9/src/Cohesive.Tests/Postgres/PostgresSingletonProjectionTests.cs) exercises the already-prepared case, SQL nulls, cancellation during decoding, slot recovery and clearing parameter values.

## Reproduce independently

Reference Npgsql 10.0.3 in a .NET 10 console project. Set `COHESIVE_POSTGRES_TEST_CONNECTION_STRING` to a disposable PostgreSQL database. The following is the control with formatting expanded.

```csharp
using Npgsql;
using NpgsqlTypes;

var dsn = Environment.GetEnvironmentVariable("COHESIVE_POSTGRES_TEST_CONNECTION_STRING")
    ?? throw new InvalidOperationException("Set the test database connection string.");
const string sql = "SELECT $1::text, 12 / $2::integer";
foreach (var reuse in new[] { false, true })
foreach (var fail in new[] { 1, 2, 3 })
{
    await using var source = NpgsqlDataSource.Create(dsn + ";Max Auto Prepare=4;Auto Prepare Min Usages=2");
    await using var db = await source.OpenConnectionAsync();
    await using var cached = new NpgsqlCommand(sql, db);
    Console.Write($"reuse {reuse} fail {fail}: ");
    for (var i = 1; i <= 5; i++)
    {
        await using var fresh = reuse ? null : new NpgsqlCommand(sql, db);
        var cmd = fresh ?? cached;
        if (cmd.Parameters.Count == 0)
        {
            cmd.Parameters.Add(new NpgsqlParameter { NpgsqlDbType = NpgsqlDbType.Text });
            cmd.Parameters.Add(new NpgsqlParameter { NpgsqlDbType = NpgsqlDbType.Integer });
        }
        cmd.Parameters[0].Value = "key" + i;
        cmd.Parameters[1].Value = i == fail ? 0 : i;
        try
        {
            await using var reader = await cmd.ExecuteReaderAsync();
            while (await reader.ReadAsync()) Console.Write($"{reader.GetInt32(1)} ");
        }
        catch (PostgresException e)
        {
            Console.Write($"PG {e.SqlState} prepared={cmd.IsPrepared} ");
        }
        catch (Exception e)
        {
            Console.Write(e.Message);
            break;
        }
        finally
        {
            cmd.Parameters[0].Value = null;
            cmd.Parameters[1].Value = null;
        }
    }
    Console.WriteLine();
}
```
