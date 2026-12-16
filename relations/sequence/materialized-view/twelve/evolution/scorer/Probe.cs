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
    public readonly List<(string Sql, object?[] Args)> Queries = [];
    public readonly List<long> MongoLimits = [];
    public readonly List<string[]> AssignmentPages = [];
    public readonly List<string> Collections = [];
    public readonly List<int> Scans = [];
    public readonly List<string> ScanCursors = [];
    public int Writes { get; private set; }
    public bool UnfinishedPage { get; private set; }

    public Probe() => ActivitySource.AddActivityListener(listener);
    public void Dispose() => listener.Dispose();

    public void Reset()
    {
        MongoLimits.Clear();
        AssignmentPages.Clear();
        Queries.Clear();
        Collections.Clear();
        Roots.Clear();
        Stops.Clear();
        Scans.Clear();
        ScanCursors.Clear();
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
            var values = parameters.Cast<NpgsqlParameter>().Select(p => p.Value).ToArray();
            if (text.StartsWith("select "))
                Queries.Add((text, values));
            if (text.StartsWith("select root from (") && values is [string, int count, ..])
            {
                if (!text.EndsWith("order by root limit $2")) Unknown.Add(text);
                ReverseLimits.Add(count);
                return;
            }
            if (text.StartsWith("select ") && text.Contains("from cohesive_root_dependencies "))
            {
                if (values is [Guid, string, int take, string[], string] && text.EndsWith("limit $3"))
                    ReverseLimits.Add(take);
                else
                    Unknown.Add(text);
                return;
            }
            if (text.Contains("from equipment_assignments ") && values.FirstOrDefault() is string[] owners)
            {
                AssignmentPages.Add(owners);
                if (!text.Contains("load_id=any($1)") ||
                    !(text.Contains("limit 101)") || (text.EndsWith("limit $2") && values is [string[], 101])))
                    Unknown.Add(text);
                return;
            }
            if (!text.StartsWith("select ") || !Regex.IsMatch(text, @"\b(from|join) (loads|stops|carriers)\b"))
                return;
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
                    // Observe key-only and full-row scans alike. The fixture key
                    // is C-collated. Match the bounded root read, not outer aliases.
                    var order = Regex.IsMatch(text, @"^select (?:\w+\.)?id\b")
                        ? @"(?:1|(?:\w+\.)?id(?: collate c)?)" : @"(?:\w+\.)?id(?: collate c)?";
                    if (values[0] is string cursor && Regex.IsMatch(text,
                        @"\bfrom loads\b[^()]*?\bwhere (?:\w+\.)?id(?: collate c)?\s*>\s*\$1 " +
                        @"order by " + order + @"(?: asc)? limit \$2(?:\s*\)|;?$)"))
                        ScanCursors.Add(cursor);
                    else
                        Unknown.Add(text);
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
                lock (Collections)
                {
                    Collections.Add(e.Command["find"].AsString);
                    MongoLimits.Add(e.Command.TryGetValue("limit", out var limit) ? limit.ToInt64() : -1);
                    var filter = e.Command["filter"].AsBsonDocument;
                    if (filter.TryGetValue("_id", out var id) && id.IsBsonDocument
                        && id.AsBsonDocument.TryGetValue("$in", out var keys))
                        Facilities.Add(keys.AsBsonArray.Select(k => k.AsString).ToArray());
                    else
                        Unknown.Add(filter.ToString());
                }
            }
            else if (e.CommandName == "aggregate")
                Unknown.Add(e.Command.ToString());
        });
        return new MongoClient(settings);
    }
}
