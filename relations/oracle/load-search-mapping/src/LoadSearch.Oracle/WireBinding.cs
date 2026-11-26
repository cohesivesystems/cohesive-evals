using System.Text.Json;
using System.Text.Json.Serialization;
using LoadSearch.Application;

namespace LoadSearch.Oracle;

static class WireBinding
{
    static readonly JsonSerializerOptions Json = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
        RespectRequiredConstructorParameters = true,
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow
    };

    sealed record Request(int Version, string Task, string Id, string Operation, LoadSearchInput Input);

    public static int Run()
    {
        var request = JsonSerializer.Deserialize<Request>(Console.In.ReadToEnd(), Json);
        if (request is null || request.Version != 1 || request.Task != "make-equipment-optional@1"
            || string.IsNullOrEmpty(request.Id) || request.Operation is not ("map" or "summarize"))
            throw new ArgumentException("Invalid load-search wire request.");

        var outcome = new LoadSearchService().Execute(request.Input);
        object observation = request.Operation == "map"
            ? new { outcome.Succeeded, outcome.Results, outcome.Failure }
            : new
            {
                outcome.Succeeded, outcome.Results, outcome.Failure,
                Summaries = outcome.Succeeded
                    ? new CustomerLoadSummaryService().Summarize(outcome.Results)
                    : null
            };
        Console.WriteLine(JsonSerializer.Serialize(new { request.Version, request.Id, observation }, Json));
        return 0;
    }
}
