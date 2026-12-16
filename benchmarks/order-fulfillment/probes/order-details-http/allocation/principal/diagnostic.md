# Isolating request setup

The [previous scoped traces](../scope/traces/allocations.json) attributed about 306 sampled B/read to the principal getter and 197 to the ambient push. Allocation ticks weight a sampled type by the traffic since the preceding tick, so those values do not give exact object sizes.

To check those leads I used synchronous, current-thread counters on the scoped control with .NET 10 in Release on macOS Arm64. A local Kestrel request had a `DefaultHttpContext` with no `IHttpAuthenticationFeature` when it entered the handler. The test below exercises default contexts in that state. Each row excludes allocation of the contexts themselves. Each column is one pass with 16,384 operations per row.

| Bytes per operation | 1 | 2 | 3 | 4 |
| --- | ---: | ---: | ---: | ---: |
| First User read | 272 | 272 | 272 | 272 |
| Second User read | 0 | 0 | 0 | 0 |
| Outer push and dispose | 160.01 | 160 | 160 | 160 |
| Nested push and dispose | 48 | 48 | 48 | 48 |

The first read creates the missing user and identity. The nested push reuses initialized async state and still allocates the disposable token. The outer scope also establishes async flow. A middleware change that stores its token in the async frame can save less than 48 bytes because the frame itself may grow. The public interface continues to return an independently disposable token.

## Repeat the diagnostic

Use a Release .NET 10 Web SDK console project with implicit usings and server GC. Reference `Cohesive.dll` and `Microsoft.Extensions.AsyncState.dll` from the [scoped control](../scope/README.md#reproduction) in `conditions/scoped/src/Fulfillment.Application/bin/Release/net10.0`. The measured loop is below. These local counters guide the investigation. All HTTP performance comparisons use the separate [native Linux runs](README.md).

```csharp
using Cohesive.Prelude;
using System.Diagnostics;

using var provider = new ServiceCollection().AddCohesiveOperationContext().BuildServiceProvider();
var scopes = provider.GetRequiredService<IOperationContextScopeFactory>();
var context = OperationContext.Create();
using var activity = new Activity("request").Start();
for (var trial = 0; trial < 4; trial++)
{
    Measure("first user", h => GC.KeepAlive(h.User));
    Measure("second user", h => GC.KeepAlive(h.User), warm: true);
    Measure("push and pop", h => scopes.Push(context).Dispose());
    using (scopes.Push(context))
        Measure("nested push and pop", h => scopes.Push(context).Dispose());
}

static void Measure(string label, Action<HttpContext> action, bool warm = false)
{
    var requests = Enumerable.Range(0, 16384).Select(_ => new DefaultHttpContext()).ToArray();
    if (warm)
        foreach (var h in requests) GC.KeepAlive(h.User);
    var before = GC.GetAllocatedBytesForCurrentThread();
    foreach (var h in requests) action(h);
    var bytes = GC.GetAllocatedBytesForCurrentThread() - before;
    Console.WriteLine($"{label} {bytes / (double)requests.Length:N2}");
}
```
