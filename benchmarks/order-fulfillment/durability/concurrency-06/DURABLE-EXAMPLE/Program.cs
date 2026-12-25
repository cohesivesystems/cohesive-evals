// From the workspace root: dotnet run --project DURABLE-EXAMPLE
using System.Security.Claims;
using Microsoft.AspNetCore.Authentication;
using Microsoft.AspNetCore.Authentication.Cookies;
using Microsoft.Extensions.Options;
using Cohesive.Adapters.AspNet;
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

if (args.Length == 0)
{
    await Recovery.Run();
    return;
}

var builder = WebApplication.CreateBuilder();
builder.Logging.SetMinimumLevel(LogLevel.Warning);
var scheduler = builder.Configuration.GetConnectionString("Scheduler")!;
builder.Services.AddCohesiveDurableTaskServices(
    client => client.UseDurableTaskScheduler(scheduler),
    worker => worker.UseDurableTaskScheduler(scheduler),
    maximumRetainedInstances: 8);

// ASP.NET enforces the operation policies. Cohesive checks the trusted caller's scope and grants.
const string scheme = CookieAuthenticationDefaults.AuthenticationScheme;
builder.Services.AddAuthentication(scheme).AddCookie(options =>
{
    options.Events.OnRedirectToAccessDenied = context =>
    {
        context.Response.StatusCode = StatusCodes.Status403Forbidden;
        return Task.CompletedTask;
    };
});
builder.Services.AddRequestOperationContext();
builder.Services.AddSingleton<IHttpOperationContextEnricher, CookieCaller>();

var origin = new ExecutionProvenance(new("sample"), new("sample/echo"), DocumentOrigin.Generated);
var process = ProcessAuthoring.Create<string, string>(
    new(new("echo"), new("1"), new("reply"), ProcessRecoveryPolicy.ContinueAttempt, origin),
    flow => flow.Return(new("reply"), flow.Input.Value));
var service = Service.Define(new("echo-service"), new("1"), origin)
    .Operation("send").Require(new("echo.write")).Run(process).ReturnAfterDurableAdmission()
    .Operation("read").Require(new("echo.read")).ReadResultOf(process);
var responses = AcceptedProcessResponses.Receipt(location => location.ResultLocation)
    .InvalidRequest(400, "Invalid").IdentityConflict(409, "Conflict")
    .AtCapacity(503).QuotaPolicyMismatch(503).Pending(202).Missing(404)
    .ExecutionFailed(424, "Rejected").EngineFailed(500, "Failed").InfrastructureError(503, "Offline");
var api = service.AcceptedApi<Message, string, string>(
    "send", "read", "/messages", "/answers/{instanceId}", responses);

// Echo has no business effects. For stateful operations supply the repository resolver here.
var prepared = service.PrepareProcess(process, _ => throw new InvalidOperationException());
var authorization = new IdentityServiceInvocationAuthorization("team", new("Team"));
var policies = builder.Services.AddAcceptedProcessAuthorization(api, authorization);
await using var app = builder.Build();
app.UseAuthentication();
app.UseRequestOperationContext();
app.UseAuthorization();
var provider = app.Services.GetRequiredService<DurableTaskServiceProcessProvider>();
var runtime = provider.Bind(prepared, api.Declaration, "echo", authorization);
app.MapServiceAcceptedProcess(api, runtime,
    (_, message) => AcceptedProcessIntent.FromRequestId(message.Id, ObservationValue.FromString(message.Text)),
    result => result.Value!.Value.GetRequiredString(), policies);

app.Urls.Add("http://127.0.0.1:0");
await app.StartAsync();
// Test-only identities. Issue signed cookies locally without exposing a sign-in route.
HttpClient Caller(string name, params string[] permissions)
{
    var identity = new ClaimsIdentity(scheme);
    identity.AddClaim(new Claim(ClaimTypes.Name, name));
    foreach (var permission in permissions) identity.AddClaim(new Claim("permission", permission));
    var options = app.Services.GetRequiredService<IOptionsMonitor<CookieAuthenticationOptions>>().Get(scheme);
    var cookie = options.TicketDataFormat.Protect(new AuthenticationTicket(new ClaimsPrincipal(identity), scheme));
    var client = new HttpClient(new HttpClientHandler { AllowAutoRedirect = false }) { BaseAddress = new Uri(app.Urls.Single()) };
    client.DefaultRequestHeaders.Add("Cookie", $"{options.Cookie.Name}={cookie}");
    return client;
}
using var reader = Caller("reader", "echo.read");
using var writer = Caller("writer", "echo.write");
var message = new Message(args[0], "hello");
async Task<string> Admit()
{
    using var receipt = await writer.PostAsJsonAsync("/messages", message);
    if ((int)receipt.StatusCode != 202) throw new Exception($"Expected POST 202, got {receipt.StatusCode}");
    return (await receipt.Content.ReadFromJsonAsync<string>())!;
}

using var denied = await reader.PostAsJsonAsync("/messages", message);
if ((int)denied.StatusCode != 403) throw new Exception("Reader admitted a message");
if (args.Length == 1)
{
    Console.WriteLine("RECEIPT " + await Admit());
    await Task.Delay(Timeout.Infinite);
    return;
}

// Recover using only the original receipt. Do not resubmit to trigger progress.
var path = args[1];
using var forbidden = await writer.GetAsync(path);
if ((int)forbidden.StatusCode != 403) throw new Exception("Writer read a result");
using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(45));
while (true)
{
    using var reply = await reader.GetAsync(path, deadline.Token);
    if ((int)reply.StatusCode != 202)
    {
        reply.EnsureSuccessStatusCode();
        if (await reply.Content.ReadFromJsonAsync<string>() != message.Text) throw new Exception("Wrong result");
        break;
    }
    await Task.Delay(100, deadline.Token);
}
if (await Admit() != path) throw new Exception("Replay changed the receipt");
await app.StopAsync();

record Message(string Id, string Text);

// Only the demo signs cookies. A real host supplies its own trusted authentication and enrichment.
sealed class CookieCaller : IHttpOperationContextEnricher
{
    public ValueTask<OperationContext> EnrichAsync(HttpContext http, OperationContext context)
    {
        if (http.User.Identity is not { IsAuthenticated: true, Name: string name })
            return ValueTask.FromResult(context);
        var actor = new PrincipalRef(name, PrincipalKind.User);
        var scope = new ScopeRef("blue", "team", PartitionKey: "blue");
        var grants = http.User.FindAll("permission").Select(c => c.Value);
        return ValueTask.FromResult(context.WithIdentityContext(new IdentityContext(actor,
            EffectiveScope: new([scope], ScopeSelectionMode.Single, ScopeSelectionSource.Ambient),
            Grants: [new(actor, scope, [.. grants], "sample")])));
    }
}
