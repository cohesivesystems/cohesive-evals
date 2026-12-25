using LoadSearch.Quality;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;
using System.Text.Json;

// A local function stays inside its enclosing component. Do not add nested bodies twice.
static (Profile.Counts Counts, Dictionary<string, Profile.Member> Members, Dictionary<string,string> Tokens)
    Inspect(string file)
{
    var tree = CSharpSyntaxTree.ParseText(File.ReadAllText(file));
    var errors = tree.GetDiagnostics().Where(d => d.Severity == DiagnosticSeverity.Error).ToArray();
    if (errors.Length > 0) throw new InvalidDataException(file + " " + errors[0]);
    var root = tree.GetRoot();
    var methods = root.DescendantNodes().OfType<BaseMethodDeclarationSyntax>().ToDictionary(m =>
    {
        var owner = ((TypeDeclarationSyntax)m.Parent!).Identifier.ValueText;
        var method = m is MethodDeclarationSyntax decl ? decl.Identifier.ValueText : ".ctor";
        return $"{owner}.{method}({string.Join(",", m.ParameterList.Parameters.Select(p => p.Type?.ToString()))})";
    });
    var members = methods.ToDictionary(k => k.Key, k => Profile.Measure(k.Value, k.Key));
    var tokens = methods.ToDictionary(k => k.Key, k =>
        string.Join("\u001f", k.Value.DescendantTokens().Select(t => t.Text)));
    return (Profile.Sum(root, members.Values.ToArray()), members, tokens);
}

foreach (var line in File.ReadLines(args[0]))
{
    var pair = line.Split('\t');
    var before = Inspect(pair[0]);
    var after = Inspect(pair[1]);
    Console.WriteLine(JsonSerializer.Serialize(new {
        initial = before.Counts, counts = after.Counts,
        peak = after.Members.Values.Max(v => v.Complexity),
        added = after.Members.Keys.Except(before.Members.Keys).ToArray(),
        dropped = before.Members.Keys.Except(after.Members.Keys).ToArray(),
        edited = before.Members.Keys.Intersect(after.Members.Keys).Where(k => before.Tokens[k] != after.Tokens[k]).ToArray(),
        members = after.Members.Values
    }));
}
