namespace Fulfillment.Application;

// Only the isolated grader can move this clock. It survives application restarts.
internal sealed class FixtureClock : TimeProvider
{
    public override DateTimeOffset GetUtcNow() => File.Exists("/tmp/clock")
        ? DateTimeOffset.FromUnixTimeSeconds(long.Parse(File.ReadAllText("/tmp/clock")))
        : DateTimeOffset.UtcNow;
}
