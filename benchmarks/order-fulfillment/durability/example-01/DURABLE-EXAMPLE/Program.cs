// From the workspace root: dotnet run --project DURABLE-EXAMPLE
using Cohesive.Adapters.AspNet.Services;
using Cohesive.Adapters.DurableTask;
using Cohesive.Api.Execution.Services;
using Cohesive.Execution;
using Cohesive.Identity;
using Cohesive.Model;
using Cohesive.Model.Serialization;
using Cohesive.Prelude;
using Cohesive.Processes.Authoring;
using Cohesive.Processes.IR;
using Microsoft.DurableTask.Client.AzureManaged;
using Microsoft.DurableTask.Worker.AzureManaged;

var builder = WebApplication.CreateBuilder(args);
var scheduler = builder.Configuration.GetConnectionString("Scheduler")!;
builder.Services.AddCohesiveDurableTaskServices(
    client => client.UseDurableTaskScheduler(scheduler),
    worker => worker.UseDurableTaskScheduler(scheduler),
    maximumRetainedInstances: 8);

// Local demonstration only. Supply authenticated identity and grants per request in production.
var actor = new PrincipalRef("reader", PrincipalKind.User);
var scope = new ScopeRef("blue", "team", PartitionKey: "blue");
var identity = new IdentityContext(actor,
    EffectiveScope: new([scope], ScopeSelectionMode.Single, ScopeSelectionSource.Ambient),
    Grants: [new(actor, scope, ["echo"], "sample")]);
builder.Services.AddScoped(_ => OperationContext.Create().WithIdentityContext(identity));

var origin = new ExecutionProvenance(new("sample"), new("sample/echo"), DocumentOrigin.Generated);
var process = ProcessAuthoring.Create<string, string>(
    new(new("echo"), new("1"), new("reply"), ProcessRecoveryPolicy.ContinueAttempt, origin),
    flow => flow.Return(new("reply"), flow.Input.Value));
var service = Service.Define(new("echo-service"), new("1"), origin)
    .Operation("send").Run(process).ReturnAfterDurableAdmission()
    .Operation("read").ReadResultOf(process);
var responses = AcceptedProcessResponses.Receipt(location => location.ResultLocation)
    .InvalidRequest(400, "Invalid").IdentityConflict(409, "Conflict")
    .AtCapacity(503).QuotaPolicyMismatch(503).Pending(202).Missing(404)
    .ExecutionFailed(424, "Rejected").EngineFailed(500, "Failed").InfrastructureError(503, "Offline");
var api = service.AcceptedApi<Message, string, string>(
    "send", "read", "/messages", "/answers/{instanceId}", responses);

// Echo has no business effects. For stateful operations supply the repository resolver here.
var prepared = service.PrepareProcess(process, _ => throw new InvalidOperationException());
await using var app = builder.Build();
var provider = app.Services.GetRequiredService<DurableTaskServiceProcessProvider>();
var runtime = provider.Bind(prepared, api.Declaration, "echo", new IdentityServiceInvocationAuthorization("team", new("Team")));
app.MapServiceAcceptedProcess(api, runtime,
    (_, message) => AcceptedProcessIntent.FromRequestId(message.Id, ObservationValue.FromString(message.Text)),
    result => result.Value!.Value.GetRequiredString());

app.Urls.Add("http://127.0.0.1:0");
await app.StartAsync();
using var http = new HttpClient { BaseAddress = new Uri(app.Urls.Single()) };
var receipt = await http.PostAsJsonAsync("/messages", new Message("one", "hello"));
receipt.EnsureSuccessStatusCode();
var path = await receipt.Content.ReadFromJsonAsync<string>();
using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(30));
while (true)
{
    using var reply = await http.GetAsync(path, deadline.Token);
    if ((int)reply.StatusCode != 202)
    {
        reply.EnsureSuccessStatusCode();
        if (await reply.Content.ReadFromJsonAsync<string>() != "hello") throw new InvalidOperationException();
        Console.WriteLine("Echo passed.");
        break;
    }
    await Task.Delay(100, deadline.Token);
}
await app.StopAsync();

record Message(string Id, string Text);
