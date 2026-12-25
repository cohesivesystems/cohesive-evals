namespace Fulfillment.Application;

// Only the grader can set the time, and only when starting the host.
internal sealed class FixtureClock(long seconds) : TimeProvider
{
    public override DateTimeOffset GetUtcNow() => DateTimeOffset.FromUnixTimeSeconds(seconds);
}
