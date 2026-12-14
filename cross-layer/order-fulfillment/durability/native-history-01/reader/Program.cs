using DurableTask.Core.History;
using Microsoft.DurableTask.Client;
using Microsoft.DurableTask.Client.AzureManaged;
using Microsoft.Extensions.DependencyInjection;
using System.Text.Json;

// Read the whole disposable hub. No application assembly, storage key or operation ID is needed.
var services = new ServiceCollection();
services.AddLogging();
services.AddDurableTaskClient(client => client.UseDurableTaskScheduler(args[0]));
await using var provider = services.BuildServiceProvider();
var client = provider.GetRequiredService<DurableTaskClient>();
var runs = new List<object>();
await foreach (var instance in client.GetAllInstancesAsync(new OrchestrationQuery()))
{
    if (instance.InstanceId.StartsWith('@')) continue; // Durable entities have their own histories.
    var history = await client.GetOrchestrationHistoryAsync(instance.InstanceId);
    var completed = history.OfType<TaskCompletedEvent>().Select(e => e.TaskScheduledId).ToHashSet();
    if (args.Length == 2 && args[1] == "--failures")
    {
        // Only retain exception types and scheduled IDs. Messages may contain request data.
        runs.Add(new {
            status = instance.RuntimeStatus.ToString(),
            scheduled = history.OfType<TaskScheduledEvent>().Count(),
            completed = completed.Count,
            failed = history.OfType<TaskFailedEvent>().Select(e => new {
                id = e.TaskScheduledId, type = e.FailureDetails?.ErrorType
            }),
            terminal = history.OfType<ExecutionCompletedEvent>().Select(e => e.FailureDetails?.ErrorType)
        });
        continue;
    }
    runs.Add(new {
        workflow = instance.Name,
        status = instance.RuntimeStatus.ToString(),
        activities = history.OfType<TaskScheduledEvent>().Select(e => new {
            id = e.EventId, name = e.Name, completed = completed.Contains(e.EventId)
        })
    });
}
Console.WriteLine(JsonSerializer.Serialize(runs));
