using LoadSearch.Application;

var builder = WebApplication.CreateBuilder(args);
builder.Services.AddSingleton(new DatabaseLoadSearch(
    RequiredPath("LoadSearch:OperationsPath"),
    RequiredPath("LoadSearch:CustomersPath")));

var app = builder.Build();
app.MapGet("/health", () => Results.Ok(new { status = "ready" }));
app.Run();

string RequiredPath(string key) =>
    builder.Configuration[key] ?? throw new InvalidOperationException($"Missing setting '{key}'.");
