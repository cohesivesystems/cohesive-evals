using System.Text.Json;
using LoadSearch.Oracle;

#if DISPATCH_NOTE
if (args is ["--dispatch-note", var target])
{
    Environment.ExitCode = await DispatchNoteChecks.RunAsync(target, baseline: false);
    return;
}
#endif

#if DATABASE_REGION
if (args is ["--seed-database", var directory])
{
    DatabaseRegionChecks.Seed(directory);
    return;
}
#endif

// Behavior-only probe. Neither C# treatment describes this implementation.
var checks = BehavioralChecks.Execute();
// The frozen baseline catches arbitrary exceptions. Preserve the distinction
// between a failed assertion and a host or transport failure.
foreach (var check in checks)
{
    if (check.Status == CheckStatus.Failed &&
        !check.Evidence.StartsWith(nameof(OracleAssertionException) + ":", StringComparison.Ordinal))
        throw new InvalidOperationException(check.Evidence);
}
Console.WriteLine(JsonSerializer.Serialize(checks.ToDictionary(c => c.Id, c => c.Status == CheckStatus.Passed)));
#if EQUIPMENT_TYPE
EquipmentTypeChecks.Run();
#endif
#if STOPS
StopsChecks.Run();
#endif
#if DATABASE_REGION
DatabaseRegionChecks.Run(args[0], baseline: false);
#endif
