using Cohesive.Processes.Execution;
using Npgsql;

static partial class Fixture
{
    // Run before timing. Replaying a submitted order must win over a changed
    // balance and revision. An existing mismatched order must never debit stock.
    internal static async Task<Dictionary<string, string>> CheckRules(
        NpgsqlDataSource db, IStore store, string arm)
    {
        var outcomes = new Dictionary<string, string>();
        async Task Expect(string name, Request request, Outcome expected)
        {
            var actual = await store.Commit(request);
            if (actual != expected)
                throw new InvalidDataException($"{store.GetType().Name}/{name}: expected {expected}, got {actual}");
            outcomes.Add(name, actual.ToString());
        }

        var order = new Request("o0", "sku0", 1, 0);
        await Reset(db, 1, 1);
        if (arm == "domain")
            CheckDomainGuards(outcomes);
        if (arm is "sdk" or "domain")
        {
            await InvalidKey("blank-id", order with { Id = " " });
            await InvalidKey("blank-sku", order with { Sku = " " });
        }
        await Expect("missing-before-debit", order with { Sku = "absent", Quantity = 0 }, Outcome.Missing);
        await Expect("negative-before-stale", order with { Quantity = -1, Expected = 7 }, Outcome.Rejected);
        await Expect("insufficient-before-stale", order with { Quantity = 2, Expected = 7 }, Outcome.Rejected);
        await Expect("revision-mismatch", order with { Expected = -1 }, Outcome.Stale);
        await Require(db, """
            SELECT (SELECT available=1 AND revision=0 AND observation_version=0 FROM stock WHERE tenant='local')
                AND NOT EXISTS (TABLE orders) AND NOT EXISTS (TABLE reservations) AND NOT EXISTS (TABLE outbox)
            """, "A refused order mutated storage");
        await Expect("exact-stock", order, Outcome.Placed);
        await Expect("replay-before-debit", order, Outcome.Replay);
        await Expect("conflict-before-debit", order with { Quantity = 0 }, Outcome.Conflict);
        await Expect("empty-before-stale", order with { Id = "o1" }, Outcome.Rejected);
        await Require(db, """
            SELECT (SELECT available=0 AND revision=1 AND observation_version=1 FROM stock WHERE tenant='local')
                AND (SELECT available=99 AND revision=0 AND observation_version=0 FROM stock WHERE tenant='other')
                AND (SELECT count(*)=1 AND bool_and((id,tenant,sku,quantity,status,observation_version)
                    = ('o0','local','sku0',1,'Submitted',0)) FROM orders)
                AND (SELECT count(*)=1 AND bool_and((id,tenant,sku,quantity,observation_version)
                    = ('o0','local','sku0',1,0)) FROM reservations)
                AND (SELECT count(*)=1 AND bool_and((id,tenant,sku,quantity,kind,observation_version)
                    = ('o0','local','sku0',1,'OrderPlaced',0)) FROM outbox)
            """, "Incorrect exact-stock placement or replay side effect");

        await Reset(db, 2, 3);
        await Expect("initial-order", order, Outcome.Placed);
        await Expect("other-sku", order with { Sku = "sku1" }, Outcome.Conflict);
        await Expect("missing-before-replay", order with { Sku = "absent" }, Outcome.Missing);
        await Require(db, """
            SELECT (SELECT available=3 AND revision=0 AND observation_version=0 FROM stock
                     WHERE tenant='local' AND id='sku1')
                AND (SELECT count(*)=1 FROM orders) AND (SELECT count(*)=1 FROM reservations)
                AND (SELECT count(*)=1 FROM outbox)
            """, "Conflicting SKU created effects");

        await Reset(db, 1, 3);
        await Execute(db, "INSERT INTO reservations VALUES ('o0','local','sku0',9,0)");
        await Expect("hold-collision", order, Outcome.Conflict);
        await Require(db, """
            SELECT (SELECT available=3 AND revision=0 AND observation_version=0 FROM stock WHERE tenant='local')
                AND NOT EXISTS (TABLE orders) AND NOT EXISTS (TABLE outbox)
                AND (SELECT count(*)=1 AND bool_and(quantity=9) FROM reservations)
            """, "Incomplete reservation rollback");
        return outcomes;

        async Task InvalidKey(string name, Request invalid)
        {
            try
            {
                await store.Commit(invalid);
            }
            catch (EphemeralProcessExecutionException ex) when (
                name == "blank-sku" && ex.InnerException is ArgumentException { ParamName: "key" })
            {
                // Point-read input errors retain the SDK's operation interruption envelope.
                outcomes.Add(name, "InvalidKey");
                return;
            }
            catch (ArgumentException ex) when (
                ex.ParamName == (name == "blank-id" ? "request.Id" : "request.Sku") ||
                (store is SdkStore && name == "blank-id" && ex.ParamName == "value"))
            {
                outcomes.Add(name, "InvalidKey");
                return;
            }
            throw new InvalidDataException($"{store.GetType().Name}/{name}: accepted malformed key");
        }
    }

    // Exercise failures that a valid schema and the tenant filter normally prevent.
    static void CheckDomainGuards(Dictionary<string, string> outcomes)
    {
        var order = new Order("o0", "local", "sku0", 1, "Submitted");
        Reject<UnauthorizedAccessException>("foreign-tenant", order with { Tenant = "other" });
        Reject<InvalidDataException>("different-id", order with { Id = "o1" });
        Reject<ArgumentNullException>("missing-status", order with { Status = null! });

        void Reject<T>(string name, Order row) where T : Exception
        {
            try
            {
                PlacementPolicy.ValidateOrder(row, order.Id);
            }
            catch (T)
            {
                outcomes.Add(name, typeof(T).Name);
                return;
            }
            throw new InvalidDataException($"Domain model accepted {name}");
        }
    }
}
