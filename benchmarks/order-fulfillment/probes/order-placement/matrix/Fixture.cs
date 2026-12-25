using Npgsql;

static class Fixture
{
    public static Task Create(NpgsqlDataSource db) => Execute(db, """
        CREATE TABLE stock(id text, tenant text, available int NOT NULL CHECK(available >= 0),
            revision int NOT NULL, observation_version bigint NOT NULL, PRIMARY KEY(tenant,id));
        CREATE TABLE orders(id text, tenant text, sku text NOT NULL, quantity int NOT NULL,
            status text NOT NULL, observation_version bigint NOT NULL, PRIMARY KEY(tenant,id));
        CREATE TABLE reservations(id text, tenant text, sku text NOT NULL, quantity int NOT NULL,
            observation_version bigint NOT NULL, PRIMARY KEY(tenant,id));
        CREATE TABLE outbox(id text, tenant text, sku text NOT NULL, quantity int NOT NULL,
            kind text NOT NULL, observation_version bigint NOT NULL, PRIMARY KEY(tenant,id));
        """);

    public static Task Reset(NpgsqlDataSource db, int skus, int available) => Execute(db, $"""
        TRUNCATE stock, orders, reservations, outbox;
        INSERT INTO stock SELECT 'sku'||n, 'local', {available}, 0, 0 FROM generate_series(0, {skus-1}) n;
        INSERT INTO stock VALUES ('sku0','other',99,0,0);
        """);

    static async Task Execute(NpgsqlDataSource db, string sql)
    {
        await using var command = db.CreateCommand(sql);
        await command.ExecuteNonQueryAsync();
    }

    static async Task Require(NpgsqlDataSource db, string sql, string check)
    {
        await using var command = db.CreateCommand(sql);
        if (await command.ExecuteScalarAsync() is not true)
            throw new InvalidDataException(check);
    }

    public static async Task CheckBehavior(NpgsqlDataSource db, IStore store)
    {
        await Reset(db, 1, 3);
        var order = new Request("o0", "sku0", 2, 0);
        async Task Expect(Request request, Outcome expected)
        {
            var actual = await store.Commit(request);
            if (actual != expected)
                throw new InvalidDataException($"{store.GetType().Name}: expected {expected}, got {actual}");
        }

        await Expect(order with { Sku = "missing" }, Outcome.Missing);
        await Expect(order with { Quantity = 0 }, Outcome.Rejected);
        await Expect(order with { Quantity = 4 }, Outcome.Rejected);
        await Expect(order with { Expected = 1 }, Outcome.Stale);
        // A collision on the last insert must undo stock, order and reservation.
        await Execute(db, "INSERT INTO outbox VALUES ('o0','local','sku0',9,'prior',0)");
        await Expect(order, Outcome.Conflict);
        await Require(db, """
            SELECT (SELECT available=3 AND revision=0 AND observation_version=0 FROM stock WHERE tenant='local')
                AND NOT EXISTS (SELECT FROM orders) AND NOT EXISTS (SELECT FROM reservations)
                AND (SELECT count(*)=1 AND bool_and(kind='prior' AND quantity=9) FROM outbox)
            """, "Incomplete rollback");
        await Execute(db, "DELETE FROM outbox");
        var same = await Task.WhenAll(store.Commit(order), store.Commit(order));
        if (same.Count(x => x == Outcome.Placed) != 1 || same.Count(x => x == Outcome.Replay) != 1)
            throw new InvalidDataException("Duplicate placement");
        await Expect(order, Outcome.Replay);
        await Expect(order with { Quantity = 1 }, Outcome.Conflict);
        var next = new Request("o1", "sku0", 1, 0);
        await Expect(next, Outcome.Stale);
        var race = await Task.WhenAll(store.Commit(next with { Expected = 1 }),
            store.Commit(next with { Id = "o2", Expected = 1 }));
        if (race.Count(x => x == Outcome.Placed) != 1 || race.Count(x => x == Outcome.Rejected) != 1)
            throw new InvalidDataException("Last-unit race");
        await Require(db, """
            SELECT (SELECT available=0 AND revision=2 AND observation_version=2 FROM stock WHERE tenant='local')
                AND (SELECT count(*)=2 AND sum(quantity)=3 FROM orders)
                AND (SELECT count(*)=2 AND sum(quantity)=3 FROM reservations)
                AND (SELECT count(*)=2 AND sum(quantity)=3 FROM outbox)
            """, "Duplicate or missing effect");
    }

    // Derive every expected row from the fixed schedule independently of both writers.
    public static Task VerifyBatch(NpgsqlDataSource db, int skus, int count) => Require(db, $"""
        WITH expected AS (
            SELECT 'o'||i AS id, 'local' AS tenant, 'sku'||(i%{skus}) AS sku, 1+i%3 AS quantity
            FROM generate_series(0,{count-1}) i
        ), balances AS (
            SELECT sku AS id, tenant, {count * 3}-sum(quantity) AS available,
                count(*) AS revision, count(*) AS observation_version FROM expected GROUP BY sku, tenant
            UNION ALL SELECT 'sku0','other',99,0,0
        )
        SELECT (SELECT count(*)={count} FROM orders)
            AND (SELECT count(*)={count} FROM reservations)
            AND (SELECT count(*)={count} FROM outbox)
            AND (SELECT count(*)={skus+1} FROM stock)
            AND NOT EXISTS (SELECT *, 'Submitted', 0 FROM expected EXCEPT TABLE orders)
            AND NOT EXISTS (SELECT *, 0 FROM expected EXCEPT TABLE reservations)
            AND NOT EXISTS (SELECT *, 'OrderPlaced', 0 FROM expected EXCEPT TABLE outbox)
            AND NOT EXISTS (TABLE balances EXCEPT TABLE stock)
        """, "Order, reservation, outbox or inventory mismatch");
}
