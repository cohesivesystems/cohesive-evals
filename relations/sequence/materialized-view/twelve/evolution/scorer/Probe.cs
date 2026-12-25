using System.Diagnostics;
using System.Text.Json;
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
        AliasReads.Clear();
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
    }

    internal void Observe(string sql, NpgsqlParameterCollection parameters)
    {
        // Explicit public.loads and "public"."loads" refer to the same fixture table.
        var text = Regex.Replace(sql.Replace("\"", "")
            .ToLowerInvariant().Trim(), @"\s+", " ");
        text = Regex.Replace(text, @"\b(from|join|into) public\.", "$1 ");
        text = text.TrimEnd(';').TrimEnd();
        if (text.StartsWith("insert into documents ") || text.StartsWith("insert into cohesive_root_documents "))
            Writes++;
        var values = parameters.Cast<NpgsqlParameter>().Select(p => p.Value).ToArray();
        if (text.StartsWith("select "))
            Queries.Add((text, values));
        if (Regex.IsMatch(text, @"^select .*\b(?:from|join) facility_aliases\b"))
        {
            ObserveAliases(sql, text, values);
            return;
        }
        if (text.StartsWith("select root from (") && values is [string, int count, ..])
        {
            if (OrderedPage(text, 1, 2)) ReverseLimits.Add(count);
            else Unknown.Add(text);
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
                !(text.Contains("limit 101)") || text.EndsWith(" limit 101") ||
                  (text.EndsWith(" limit $2") && values is [string[], 101])))
                Unknown.Add(text);
            return;
        }
        if (!text.StartsWith("select ") || !Regex.IsMatch(text, @"\b(from|join) (loads|stops|carriers)\b"))
            return;
        // A key array can drive an owner search. Never count it as hydrated roots.
        if (values.FirstOrDefault() is string[] && !text.Contains("any($1)"))
        {
            ObserveArrayLookup(text, values);
            return;
        }
        if (values.FirstOrDefault() is string[] ids)
        {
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

    // Preserve the SQL and raw arguments in Queries. Compare the observed pairs independently
    // of which side of the join supplies them and without forming a Cartesian product.
    readonly List<(string Buyer, string Site)[]> AliasReads = [];

    public bool HasAliasPairs(params (string Buyer, string Site)[] expected) =>
        AliasReads.Count == 1 && AliasReads[0].Order().SequenceEqual(expected.Order());

    void ObserveAliases(string sql, string text, object?[] values)
    {
        if (values is [string[] buyers, string[] sites, ..] && buyers.Length == sites.Length &&
            Regex.IsMatch(text, @"\bunnest\s*\(\s*\$1::text\[\]\s*,\s*\$2::text\[\]\s*\)"))
        {
            if (Bounded(text, values, 2))
                AliasReads.Add(buyers.Zip(sites).ToArray());
            else Unknown.Add(text);
            return;
        }
        // Read the declared JSON column names before normalization removes identifier quotes.
        if (values is [string json, ..] && Bounded(text, values, 1))
        {
            var columns = Regex.Match(sql, """
                (?i:jsonb_to_recordset\s*\(\s*\$1::jsonb\s*\)\s+(?:as\s+)?\w+\s*\()\s*(customer_id|"customer_id"|"CustomerId")\s+(?i:text)\s*,\s*(facility_id|"facility_id"|"FacilityId")\s+(?i:text)\s*\)
                """);
            if (columns.Success && TryPairs(json, columns.Groups[1].Value.Trim('"'),
                columns.Groups[2].Value.Trim('"'), out var pairs))
            {
                AliasReads.Add(pairs);
                return;
            }
        }
        Unknown.Add(text);
    }

    static bool Bounded(string text, object?[] args, int keys) =>
        args.Length == keys && text.EndsWith(" limit 101") ||
        args.Length == keys + 1 && args[keys] is 101 && text.EndsWith($" limit ${keys + 1}");

    static bool TryPairs(string json, string buyer, string site, out (string, string)[] pairs)
    {
        pairs = [];
        try
        {
            using var document = JsonDocument.Parse(json);
            if (document.RootElement.ValueKind != JsonValueKind.Array) return false;
            pairs = new (string, string)[document.RootElement.GetArrayLength()];
            int i = 0;
            foreach (var row in document.RootElement.EnumerateArray())
            {
                if (row.ValueKind != JsonValueKind.Object ||
                    !row.TryGetProperty(buyer, out var a) || a.ValueKind != JsonValueKind.String ||
                    !row.TryGetProperty(site, out var b) || b.ValueKind != JsonValueKind.String)
                    return false;
                pairs[i++] = (a.GetString()!, b.GetString()!);
            }
            return true;
        }
        catch (JsonException)
        {
            return false;
        }
    }

    static bool OrderedPage(string text, int cursor, int limit) =>
        Regex.IsMatch(text, $@"\b(?<key>(?:\w+\.)?(?:id|load_id|root))(?: collate c)?\s*>\s*\${cursor}\b.* order by \k<key>(?: collate c)?(?: asc)? limit \${limit}$");

    void ObserveArrayLookup(string text, object?[] values)
    {
        var arrays = Regex.Match(text, @"\bunnest\s*\(\s*\$1::text\[\]\s*(?:,\s*\$(?<second>[24])::text\[\]\s*)?\)");
        // Some implementations check existence for the two change images before paging.
        if (values is [string[] left, string[] right] && left.Length == right.Length && left.Length <= 2 &&
            arrays.Groups["second"].Value == "2" && text.StartsWith("select p.customer_id,p.facility_id from unnest(") &&
            text.Contains("where exists ( select 1 from stops ") && text.EndsWith(") limit 101"))
            return;

        switch (values)
        {
            case [string[] a, string[] b, string, int take] when arrays.Groups["second"].Value == "2" &&
                a.Length == b.Length && OrderedPage(text, 3, 4):
                ReverseLimits.Add(take);
                break;
            case [string[] x, string, int take, string[] y] when arrays.Groups["second"].Value == "4" &&
                x.Length == y.Length && OrderedPage(text, 2, 3):
                ReverseLimits.Add(take);
                break;
            case [string[] keys, string, int take] when OrderedPage(text, 2, 3) &&
                (arrays.Success && !arrays.Groups["second"].Success ||
                 keys.Length % 2 == 0 && Regex.IsMatch(text, @"generate_series\(1,\s*cardinality\(\$1::text\[\]\),\s*2\)")):
                ReverseLimits.Add(take);
                break;
            default:
                Unknown.Add(text);
                break;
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
