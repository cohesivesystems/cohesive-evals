using System.Diagnostics;

sealed partial class PoolClock
{
    internal sealed partial class Span
    {
        internal OrderClock? Order { get; private set; }

        internal void StartOrder()
        {
            Order = new();
            Start();
        }

        internal OrderTimes FinishOrder(bool placed) => Order!.Finish(opened, closing, placed);
    }

    internal readonly record struct OrderTimes(int commands, long beforeFirst, long first,
        long later, long completion, long afterCompletion, bool committed);

    // Npgsql 10.0.3 emits one execution pair per command or batch. The final
    // connector action surrounds COMMIT or the implicit ROLLBACK on disposal.
    internal sealed class OrderClock
    {
        long lastAction, sent, received, firstStart, first, later, finishStart, finished;
        int commands;
        bool committed;

        internal void Mark(string? name)
        {
            switch (name)
            {
                case "StartUserAction":
                    lastAction = Stopwatch.GetTimestamp();
                    break;
                case "ExecutingCommand" or "ExecutingBatch":
                    if (sent != 0 || finished != 0) throw new InvalidDataException("Unexpected dispatch");
                    sent = Stopwatch.GetTimestamp();
                    if (commands == 0) firstStart = sent;
                    break;
                case "CommandExecutionCompleted" or "BatchExecutionCompleted":
                    if (sent == 0) throw new InvalidDataException("Missing dispatch");
                    received = Stopwatch.GetTimestamp();
                    if (commands++ == 0) first = received - sent;
                    else later += received - sent;
                    sent = 0;
                    break;
                case "RolledBackTransaction" or "CommittedTransaction":
                    if (finished != 0) throw new InvalidDataException("Duplicate transaction end");
                    finishStart = lastAction;
                    finished = Stopwatch.GetTimestamp();
                    committed = name == "CommittedTransaction";
                    break;
            }
        }

        internal OrderTimes Finish(long opened, long closing, bool placed)
        {
            if (commands == 0 || sent != 0 || firstStart < opened || finishStart < received ||
                finished <= finishStart || finished > closing || placed != committed)
                throw new InvalidDataException($"Bad transaction sequence {commands}/{sent}/{firstStart}/{received}/{finishStart}/{finished}/{closing}/{placed}/{committed}");
            return new(commands, firstStart - opened, first, later, finished - finishStart,
                closing - finished, committed);
        }
    }
}
