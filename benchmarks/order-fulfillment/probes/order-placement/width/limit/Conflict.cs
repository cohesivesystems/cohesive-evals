using Microsoft.EntityFrameworkCore;
using Npgsql;

sealed class OutboxConflict(int operations) : Exception
{
    public int Operations { get; } = operations;
}

static partial class Fixture
{
    // A duplicate final key must undo even the writes sent in earlier exchanges.
    internal static async Task<object> CheckConflict(NpgsqlDataSource db, BasketStore store, string arm, int width)
    {
        await Reset(db, width, 16);
        await Execute(db, "INSERT INTO outbox VALUES ('o0','local','sku0',9,'prior',0)");
        int? operations = null;
        string failure;
        try
        {
            await store.Place(Basket.Create(0, 1, width, false), true);
            throw new InvalidDataException("Expected a conflict at the outbox key");
        }
        catch (OutboxConflict conflict) when (arm == "sdk")
        {
            failure = "processes.atomic.conflict";
            operations = conflict.Operations;
        }
        catch (DbUpdateException error) when (arm == "ef" &&
            error.InnerException is PostgresException pg && DuplicateEvent(pg))
        {
            failure = PostgresErrorCodes.UniqueViolation;
        }
        catch (PostgresException pg) when (arm == "csharp" && DuplicateEvent(pg))
        {
            failure = pg.SqlState;
        }

        await Require(db, $"""
            WITH original AS (
                SELECT 'sku'||i, 'local', 16, 0, 0 FROM generate_series(0,{width-1}) i
                UNION ALL SELECT 'sku0','other',99,0,0
            )
            SELECT (SELECT count(*)={width+1} FROM stock)
                AND NOT EXISTS (TABLE original EXCEPT ALL TABLE stock)
                AND NOT EXISTS (TABLE orders) AND NOT EXISTS (TABLE reservations)
                AND (SELECT count(*)=1 AND bool_and(id='o0' AND tenant='local' AND sku='sku0'
                    AND quantity=9 AND kind='prior' AND observation_version=0) FROM outbox)
            """, "Outbox conflict left partial writes");
        return new { width, arm, failure, operations };
    }

    static bool DuplicateEvent(PostgresException error) =>
        error.SqlState == PostgresErrorCodes.UniqueViolation && error.ConstraintName == "outbox_pkey";
}
