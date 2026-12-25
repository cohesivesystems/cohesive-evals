using System.Diagnostics;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Logging.Abstractions;

// The driver only enables the pinned Npgsql connection category. Never format SQL,
// connection strings or messages. AsyncLocal follows a call across await boundaries.
sealed class PoolClock : ILoggerFactory, ILogger
{
    static readonly AsyncLocal<Span?> Active = new();

    internal sealed class Span
    {
        long opening, opened, closing, closed;
        int state;

        internal void Start() => Active.Value = this;

        internal void Mark(string? name)
        {
            switch (name)
            {
                case "OpeningConnection" when state == 0: opening = Stopwatch.GetTimestamp(); break;
                case "OpenedConnection" when state == 1: opened = Stopwatch.GetTimestamp(); break;
                case "ClosingConnection" when state == 2: closing = Stopwatch.GetTimestamp(); break;
                case "ClosedConnection" when state == 3: closed = Stopwatch.GetTimestamp(); break;
                case "OpeningConnection" or "OpenedConnection" or "ClosingConnection" or "ClosedConnection":
                    throw new InvalidDataException($"Unexpected {name} at state {state}");
                default: return;
            }
            ++state;
        }

        internal void Save(long sent, long duration, Timings times, int index)
        {
            if (state != 4 || opening < sent || opened < opening || closing < opened ||
                closed < closing || closed > sent + duration)
                throw new InvalidDataException($"Invalid logical connection interval at state {state}");
            times.before[index] = opening - sent;
            times.open[index] = opened - opening;
            times.held[index] = closing - opened;
            times.close[index] = closed - closing;
        }
    }

    internal sealed class Timings(int count)
    {
        public long[] before { get; } = new long[count];
        public long[] open { get; } = new long[count];
        public long[] held { get; } = new long[count];
        public long[] close { get; } = new long[count];
    }

    public ILogger CreateLogger(string categoryName) =>
        categoryName == "Npgsql.Connection" ? this : NullLogger.Instance;
    public bool IsEnabled(LogLevel level) => Active.Value is not null;
    public void Log<T>(LogLevel level, EventId id, T state, Exception? error, Func<T, Exception?, string> format) =>
        Active.Value?.Mark(id.Name);
    public IDisposable? BeginScope<T>(T state) where T : notnull => null;
    public void AddProvider(ILoggerProvider provider) => throw new NotSupportedException();
    public void Dispose() { }
}
