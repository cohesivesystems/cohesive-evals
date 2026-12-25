using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;
using SonarAnalyzer.CSharp.Metrics;
namespace LoadSearch.Quality;


// Load Search calibration vocabulary. Keep physical names explicit, especially irregular plurals.
static class Profile
{
    static readonly Dictionary<string, string> Tables = new()
    {
        ["loads"]="Load", ["carriers"]="Carrier", ["customers"]="Customer",
        ["account_managers"]="AccountManager", ["facility_aliases"]="FacilityAlias",
        ["equipment_assignments"]="EquipmentAssignment", ["equipment"]="Equipment",
        ["equipment_types"]="EquipmentType", ["stops"]="Stop", ["shipments"]="Shipment",
        ["tracking_events"]="TrackingEvent", ["dispatch_notes"]="DispatchNote",
        ["facilities"]="Facility", ["preferences"]="Preferences", ["profiles"]="Profile"
    };
    static readonly HashSet<string> Domain = [.. Tables.Values, "Document", "RouteDocument",
        "Item", "Visit", "AssignedUnit"];
    static readonly HashSet<string> Execution = ["IMongoDatabase", "JsonSerializer", "ExecuteScalarAsync",
        "ExecuteNonQueryAsync", "ExecuteReaderAsync", "BeginTransactionAsync", "CommitAsync",
        "ReadAsync", "ReadBounded", "ReadLookup", "GetCollection", "RefreshOwners", "Command"];
    static readonly HashSet<string> ReaderMethods = ["GetString", "GetInt32", "GetBoolean", "GetValue",
        "GetFieldValue", "IsDBNull", "GetGuid"];
    static readonly HashSet<string> Plumbing = ["InitializeAsync", "BackfillAsync", "GetAsync",
        "ApplyAsync", "Open", "Tables", "VisitTables", "For", "ForIndexedSources", "Input", "Bind", "Table"];
    static readonly HashSet<string> Sql = ["select", "with", "insert", "update", "delete",
        "create", "alter", "drop", "truncate", "join", "where", "from"];

    public record Member(string Key, int Line, int Lines, string Kind, int Complexity,
        string[] Entities, string[] Canonical, int Reads, int QueryLines, string[] Signals);

    public record Counts(int sloc, int domain_sloc, int tangled_sloc, int wiring_sloc,
        int infra_sloc, int cognitive, int query_lines, int positional_reads, int entity_sites);

    public static IEnumerable<int> SourceLines(SyntaxNode node) =>
        node.DescendantTokens().SelectMany(t => {
            var span = t.GetLocation().GetLineSpan();
            return Enumerable.Range(span.StartLinePosition.Line,
                span.EndLinePosition.Line - span.StartLinePosition.Line + 1);
        }).Distinct().Where(i => !string.IsNullOrWhiteSpace(node.SyntaxTree.GetText().Lines[i].ToString()));

    static string[] Words(string text) =>
        text.ToLowerInvariant().Split([' ', '\t', '\r', '\n', '(', ')', '.', ',', ';', '"', '=', ':'],
            StringSplitOptions.RemoveEmptyEntries);

    // Literal-content inspection only. C# calls and nullable syntax are never parsed as SQL.
    static bool IsQuery(SyntaxNode node)
    {
        var words = Words(node is LiteralExpressionSyntax l ? l.Token.ValueText :
            string.Concat(((InterpolatedStringExpressionSyntax)node).Contents.Select(c =>
                c is InterpolatedStringTextSyntax t ? t.TextToken.ValueText : " ? ")));
        return words.Length > 1 && Sql.Contains(words[0]);
    }

    static bool IsRead(SyntaxNode node) => node switch
    {
        InvocationExpressionSyntax { Expression: MemberAccessExpressionSyntax access } call =>
            ReaderMethods.Contains(access.Name.Identifier.ValueText) && call.ArgumentList.Arguments.Count == 1,
        ElementAccessExpressionSyntax { Expression: IdentifierNameSyntax id } index =>
            id.Identifier.ValueText is "r" or "row" or "rows" or "reader" or "doc" &&
            index.ArgumentList.Arguments is [{ Expression: LiteralExpressionSyntax }],
        _ => false
    };

    public static Member Measure(BaseMethodDeclarationSyntax method, string key)
    {
        var nodes = method.DescendantNodes().ToArray();
        var names = nodes.OfType<SimpleNameSyntax>().Select(id => id.Identifier.ValueText).ToHashSet();
        var literals = nodes.Where(n => n.IsKind(SyntaxKind.StringLiteralExpression)
            || n is InterpolatedStringExpressionSyntax).ToArray();
        var queries = literals.Where(IsQuery).ToArray();
        var queryLines = queries.SelectMany(SourceLines).Distinct().Count();
        var words = queries.SelectMany(n => Words(n.ToString())).ToHashSet();
        foreach (var literal in literals.OfType<LiteralExpressionSyntax>())
            words.Add(literal.Token.ValueText.ToLowerInvariant());
        var typed = Tables.Values.Where(names.Contains).Order().ToArray();
        var entities = typed.Concat(Tables.Where(t => words.Contains(t.Key)).Select(t => t.Value))
            .Distinct().Order().ToArray();
        var signals = names.Where(s => s.StartsWith("Npgsql") || Execution.Contains(s)).ToHashSet();
        var reads = nodes.Count(IsRead);
        if (queryLines > 0) signals.Add("SQL");
        if (reads > 0) signals.Add("reader");
        var cognitive = CSharpCognitiveComplexityMetric.GetComplexity(method).Complexity;
        var calls = nodes.OfType<InvocationExpressionSyntax>().Select(c =>
            (c.Expression as MemberAccessExpressionSyntax)?.Name.Identifier.ValueText
            ?? (c.Expression as SimpleNameSyntax)?.Identifier.ValueText).ToArray();
        var wiring = cognitive == 0 && reads == 0 && queryLines == 0 &&
            !nodes.Any(n => n is AwaitExpressionSyntax or ThrowExpressionSyntax or ThrowStatementSyntax) &&
            (method is ConstructorDeclarationSyntax && calls.All(c => c is "Open")
             || method.ExpressionBody != null && calls.Length > 0 && calls.All(c => c != null && Plumbing.Contains(c)));
        // A generic read returning Document is infrastructure unless it also handles a rule.
        var bodyNames = nodes.OfType<SimpleNameSyntax>().Where(n =>
            n.Ancestors().Any(a => a is BlockSyntax or ArrowExpressionClauseSyntax))
            .Select(n => n.Identifier.ValueText);
        var domain = entities.Length > 0 || bodyNames.Intersect(Domain).Any(n =>
            n is not ("Document" or "RouteDocument") || !names.Contains("Deserialize"));
        var kind = (wiring, domain, signals.Count) switch
        {
            (true, _, _) => "wiring",
            (_, true, 0) => "domain",
            (_, true, _) => "tangled",
            _ => "infra"
        };
        return new(key, method.GetLocation().GetLineSpan().StartLinePosition.Line+1,
            SourceLines(method).Count(), kind, cognitive, entities, typed, reads, queryLines, signals.Order().ToArray());
    }

    public static Counts Sum(SyntaxNode root, Member[] methods)
    {
        int In(string category) => methods.Where(m => m.Kind == category).Sum(m => m.Lines);
        return new(SourceLines(root).Count(), In("domain"), In("tangled"), In("wiring"), In("infra"),
            methods.Sum(m => m.Complexity), methods.Sum(m => m.QueryLines), methods.Sum(m => m.Reads),
            methods.Where(m => m.Kind != "wiring").Sum(m => m.Entities.Length));
    }
}
