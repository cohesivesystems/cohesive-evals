using Elastic.Clients.Elasticsearch;

internal sealed record Entry(string OrderId, int Priority);
internal sealed record PageDocument<TRow>(TRow[] Rows);

internal sealed class PageStore(ElasticsearchClient client, string index)
{
    public async Task Replace<TRow>(string location, TRow[] rows, CancellationToken ct)
    {
        var response = await client.IndexAsync(new PageDocument<TRow>(rows), i => i.Index(index).Id(location), ct);
        if (!response.IsValidResponse) throw new IOException(response.DebugInformation);
    }

    public async Task<IResult> Read(string id, CancellationToken ct)
    {
        var response = await client.GetAsync<PageDocument<Entry>>(index, id, ct);
        if (response.Found && response.Source is { } page) return Results.Ok(page.Rows);
        if (response.ApiCallDetails.HttpStatusCode == 404 && response.ElasticsearchServerError is null)
            return Results.Ok(Array.Empty<Entry>());
        return Results.StatusCode(StatusCodes.Status503ServiceUnavailable);
    }
}
