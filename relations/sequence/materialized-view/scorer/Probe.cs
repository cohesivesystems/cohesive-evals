using System.Diagnostics;
using System.Text.RegularExpressions;
using MongoDB.Driver;
using MongoDB.Driver.Core.Events;
using Npgsql;

// Observe commands at driver boundaries. Never ask the implementation to report its own work.
sealed class Probe : IDisposable
{
    readonly ActivityListener listener = new()
    {
        ShouldListenTo = source => source.Name == "Npgsql",
        Sample = (ref ActivityCreationOptions<ActivityContext> _) => ActivitySamplingResult.AllData
    };
    public readonly List<string[]> Roots = [], Stops = [], Facilities = [];
    public readonly List<int> Scans = [];
    public readonly List<string> FullRootCursors = [];
    public int Writes { get; private set; }
    public bool UnfinishedPage { get; private set; }

    public Probe() => ActivitySource.AddActivityListener(listener);
    public void Dispose() => listener.Dispose();

    public void Reset()
    {
        Roots.Clear();
        Stops.Clear();
        Scans.Clear();
        FullRootCursors.Clear();
        ReverseLimits.Clear();
        Unknown.Clear();
        Facilities.Clear();
        Writes = 0;
        UnfinishedPage = false;
    }

    public NpgsqlDataSource Source(string connection)
    {
        var builder = new NpgsqlDataSourceBuilder(connection);
        builder.ConfigureTracing(t => t
            .ConfigureCommandEnrichmentCallback((_, command) => Observe(command.CommandText, command.Parameters))
            .ConfigureBatchEnrichmentCallback((_, batch) =>
            {
                foreach (NpgsqlBatchCommand command in batch.BatchCommands)
                    Observe(command.CommandText, command.Parameters);
            }));
        return builder.Build();

        void Observe(string sql, NpgsqlParameterCollection parameters)
        {
            // Explicit public.loads and "public"."loads" refer to the same fixture table.
            var text = Regex.Replace(sql.Replace("\"", "")
                .ToLowerInvariant().Trim(), @"\s+", " ");
            text = Regex.Replace(text, @"\b(from|join|into) public\.", "$1 ");
            if (text.StartsWith("insert into documents ") || text.StartsWith("insert into cohesive_root_documents "))
                Writes++;
            if (!text.StartsWith("select ") || !Regex.IsMatch(text, @"\b(from|join) (loads|stops|carriers)\b"))
                return;
            var values = parameters.Cast<NpgsqlParameter>().Select(p => p.Value).ToArray();
            if (values.FirstOrDefault() is string[] ids)
            {
                if (!text.Contains("any($1)"))
                {
                    Unknown.Add(text);
                    return;
                }
                if (text.Contains("from loads "))
                {
                    if (Roots.Count > Writes)
                        UnfinishedPage = true;
                    Roots.Add(ids);
                }
                else if (text.Contains("from stops "))
                    Stops.Add(ids);
                return;
            }
            if (values.Length == 0)
            {
                Scans.Add(int.MaxValue);
                return;
            }
            // A reverse scan can bind extra predicates after key, cursor and page size.
            // Require the outer LIMIT to use the declared third parameter in that case.
            if (values is [string, string, int pageSize, _, ..] && Regex.IsMatch(text, @"\blimit \$3;?$"))
            {
                ReverseLimits.Add(pageSize);
                return;
            }
            if (values.LastOrDefault() is int limit && text.Contains("limit "))
            {
                if (Roots.Count > Writes)
                    UnfinishedPage = true;
                if (values.Length == 2)
                {
                    Scans.Add(limit);
                    // A joined scan must limit roots before any scalar lookup.
                    const string scan = "select * from loads where id collate c > $1 order by id collate c limit $2";
                    var joined = text.StartsWith("select r.*, ", StringComparison.Ordinal)
                        && text.Contains($" from ({scan}) r left join ", StringComparison.Ordinal)
                        && text.EndsWith(" order by r.id collate c limit ($2::bigint + 1)", StringComparison.Ordinal);
                    if (values[0] is string cursor && (text == scan || joined))
                        FullRootCursors.Add(cursor);
                }
                else if (values.Length == 3)
                    ReverseLimits.Add(limit);
                else
                    Unknown.Add(text);
                return;
            }
            Unknown.Add(text);
        }
    }

    public readonly List<int> ReverseLimits = [];
    public readonly List<string> Unknown = [];
    public MongoClient Client(string uri)
    {
        var settings = MongoClientSettings.FromConnectionString(uri);
        settings.ServerSelectionTimeout = TimeSpan.FromSeconds(3);
        settings.ClusterConfigurator = cluster => cluster.Subscribe<CommandStartedEvent>(e =>
        {
            if (e.CommandName == "find")
            {
                var filter = e.Command["filter"].AsBsonDocument;
                if (filter.TryGetValue("_id", out var id) && id.IsBsonDocument
                    && id.AsBsonDocument.TryGetValue("$in", out var keys))
                    Facilities.Add(keys.AsBsonArray.Select(k => k.AsString).ToArray());
                else
                    Unknown.Add(filter.ToString());
            }
            else if (e.CommandName == "aggregate")
                Unknown.Add(e.Command.ToString());
        });
        return new MongoClient(settings);
    }
}
