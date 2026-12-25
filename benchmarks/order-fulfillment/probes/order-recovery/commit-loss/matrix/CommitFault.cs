using System.Diagnostics;
using Cohesive.Adapters.Postgres;
using Cohesive.Execution;
using Cohesive.Prelude;
using Cohesive.Processes.Execution;
using Cohesive.Storage.Processes;
using Npgsql;

// Each trial owns one new database. Only the selected commit uses the fault
// connection. PostgreSQL itself decides whether the transaction was durable.
sealed class CommitFault(string order, NpgsqlConnection admin, NpgsqlConnection control, NpgsqlDataSource target)
{
    public static string Connection(string host) =>
        $"Host={host};Database=shipping_cut;Username=postgres;Password=fixture-only";
    public static PostgresProcessDurableStore Store(NpgsqlDataSource source) =>
        new(source, new("orders", schema: "public", table: "shipping"));

    public static async Task Prepare(string host)
    {
        await using var admin = new NpgsqlConnection(Connection(host) + ";Database=postgres");
        await admin.OpenAsync();
        await new NpgsqlCommand("CREATE DATABASE shipping_cut", admin).ExecuteNonQueryAsync();
        await using var db = NpgsqlDataSource.Create(Connection(host));
        await Store(db).EnsureCreatedAsync(OperationContext.Create());
        // A deferred trigger provides a barrier inside COMMIT before WAL commit.
        await using var setup = db.CreateCommand("""
            CREATE FUNCTION wait_at_commit() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                IF current_setting('application_name') = 'shipping-cut' THEN
                    PERFORM pg_advisory_xact_lock(525208);
                END IF;
                RETURN NULL;
            END $$;
            CREATE CONSTRAINT TRIGGER wait_at_commit AFTER UPDATE ON public.shipping_instances
                DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION wait_at_commit();
            """);
        await setup.ExecuteNonQueryAsync();
    }

    readonly bool before = order.EndsWith("-before");
    readonly bool sustained = !order.StartsWith("brief-");
    readonly PostgresProcessDurableStore selected = Store(target);
    ProcessDurableCommit? original;
    readonly List<string> attempts = [];
    string? barrier;
    bool closed;

    public object Evidence => new
    {
        barrier, attempts, revision = original?.ExpectedRevision.Ordinal,
        commit = original?.Id.Value, closed
    };

    bool Match(ProcessDurableCheckpoint checkpoint) => order.StartsWith("finish-")
        ? checkpoint.Continuation.Terminal.Kind == ExecutionTerminalOutcomeKind.Completed
        : checkpoint.DurableOperations.Any(op =>
            op.Request.Contract.Definition.DefinitionId.Value == "authorize" &&
            op.Status == DurableOperationStatus.Acknowledged);

    async Task Execute(string sql) =>
        await new NpgsqlCommand(sql, control).ExecuteNonQueryAsync();

    public async Task Reopen()
    {
        if (closed) await new NpgsqlCommand("ALTER DATABASE shipping_cut ALLOW_CONNECTIONS true", admin).ExecuteNonQueryAsync();
    }

    public async Task<ProcessStoreMutationResult> Commit(OperationContext context, ProcessDurableCommit commit,
        IProcessDurableStore inner)
    {
        if (original == null ? !Match(commit.Checkpoint) : commit.Id != original.Id)
            return await inner.CommitAsync(context, commit);
        bool first = original == null;
        original ??= commit;
        if (!ReferenceEquals(original, commit))
            throw new InvalidDataException("Ambiguous retry changed the commit");
        if (first && before) await Execute("SELECT pg_advisory_lock(525208)");
        var pending = (first || sustained ? selected : inner).CommitAsync(context, commit);
        if (first)
        {
            try
            {
                await Interrupt(pending);
            }
            catch (Exception error)
            {
                // Setup failures must not enter the runtime’s ambiguous-commit retry policy.
                throw new InvalidOperationException("Could not establish the interruption", error);
            }
            finally
            {
                if (before) await Execute("SELECT pg_advisory_unlock(525208)");
            }
        }
        try
        {
            var result = await pending;
            attempts.Add(result.Disposition.ToString());
            return result;
        }
        catch (NpgsqlException error)
        {
            attempts.Add(error.SqlState ?? "disconnect");
            throw;
        }
    }

    async Task Interrupt(Task pending)
    {
        // With synchronous_commit=on and an absent standby, SyncRep occurs
        // after local commit but before the success response is sent.
        var timeout = Stopwatch.StartNew();
        while (timeout.Elapsed < TimeSpan.FromSeconds(10))
        {
            if (pending.IsCompleted)
            {
                await pending;
                throw new InvalidDataException("Selected commit bypassed the PostgreSQL barrier");
            }
            await using var query = new NpgsqlCommand("""
                SELECT pid FROM pg_stat_activity
                WHERE datname = current_database() AND application_name = 'shipping-cut'
                    AND state = 'active' AND wait_event = $1 AND query ILIKE 'COMMIT%'
                """, control);
            query.Parameters.AddWithValue(before ? "advisory" : "SyncRep");
            if (await query.ExecuteScalarAsync() is int pid)
            {
                barrier = before ? "advisory" : "SyncRep";
                if (sustained)
                {
                    await new NpgsqlCommand("ALTER DATABASE shipping_cut ALLOW_CONNECTIONS false", admin).ExecuteNonQueryAsync();
                    closed = true;
                }
                await using var kill = new NpgsqlCommand("SELECT pg_terminate_backend($1, 3000)", control);
                kill.Parameters.AddWithValue(pid);
                if (await kill.ExecuteScalarAsync() is not true)
                    throw new InvalidDataException("Failed to interrupt fixture backend");
                return;
            }
            await Task.Delay(10);
        }
        throw new TimeoutException($"Missing PostgreSQL commit barrier for {order}");
    }
}
