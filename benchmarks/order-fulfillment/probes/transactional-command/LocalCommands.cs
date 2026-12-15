using Cohesive.Adapters.Postgres;
using Cohesive.Prelude;
using Cohesive.Transitions.IR;

namespace Fulfillment.Application;

// Prototype over the public PostgreSQL API. All prepared steps use the host's trusted partition.
// Restrict this to local state changes without receipts, external effects or automatic retries.
internal sealed class LocalCommands(PostgresPersistenceRegistration storage, string partition,
    Func<CancellationToken, OperationContext> contextFor)
{
    sealed class Abort(IResult reply) : Exception
    {
        public IResult Reply => reply;
    }

    internal sealed class Scope(PostgresLocalTransaction tx, OperationContext context, string partition,
        Func<IResult> conflict)
    {
        public async Task<(T State, bool Applied)> ApplyOrReplay<T, TInput, TOutcome>(
            PostgresLocalTransition<T, TInput, TOutcome> step, string id, TInput input,
            Func<T, bool> replayWhen) where T : notnull
        {
            var result = await step.ApplyAsync(tx, context, partition: partition, id: id,
                input: input, invocation: new("primary"));
            if (result is null) throw new Abort(Results.NotFound());
            if (result.Kind == TransitionDecisionKind.Applied) return (result.State, true);
            if (replayWhen(result.State)) return (result.State, false);
            throw new Abort(conflict());
        }

        public async Task RequireApplied<T, TInput, TOutcome>(
            PostgresLocalTransition<T, TInput, TOutcome> step, string id, TInput input) where T : notnull
        {
            var result = await step.ApplyAsync(tx, context, partition: partition, id: id,
                input: input, invocation: new("dependent"));
            if (result is not { Kind: TransitionDecisionKind.Applied })
                throw new Abort(conflict());
        }
    }

    // Translate the reply only outside the transaction. A normal callback return commits.
    public async Task<IResult> Execute<T>(PostgresQueryReader<string, T?> read, string id,
        CancellationToken token, Func<IResult> conflict, Func<Scope, T, Task<IResult>> body) where T : class
    {
        var context = contextFor(token);
        try
        {
            return await storage.InTransactionAsync(async tx =>
            {
                var row = await read.ReadAsync(tx, id, token);
                if (row is null) throw new Abort(Results.NotFound());
                var reply = await body(new Scope(tx, context, partition, conflict), row);
                if (reply is not IStatusCodeHttpResult { StatusCode: >= 200 and < 300 })
                    throw new Abort(reply);
                token.ThrowIfCancellationRequested();
                return reply;
            }, token);
        }
        catch (Abort failure)
        {
            return failure.Reply;
        }
    }
}
