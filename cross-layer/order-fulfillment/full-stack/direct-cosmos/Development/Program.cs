using System.Reflection;
using System.Text.Json;

using Cohesive.Model.Serialization;
using Cohesive.Relations.Serialization;
using Cohesive.Semantics;
using Fulfillment.Application;

if (args.Length != 1) throw new ArgumentException("Usage: Fulfillment.Development <workspace-root>");
var root = Path.GetFullPath(args[0]);
var inputs = SemanticWorkspaceExport.DiscoverInputs(root, ["src", "Development"],
    ["Directory.Build.props", "global.json", "NuGet.config", "dependency-manifest.json", "DEVELOPMENT.md",
     ..Directory.EnumerateFiles(Path.Combine(root, "packages"), "Cohesive*.nupkg").Select(path => Path.GetRelativePath(root, path))]);
var version = typeof(SemanticWorkspaceExport).Assembly.GetCustomAttribute<AssemblyInformationalVersionAttribute>()!.InformationalVersion;
var output = SemanticWorkspaceExport.WriteDocuments(root, "artifacts/development.json", inputs, version, _ =>
{
    var requests = new[] { PickList.Eligible.CompilationRequest };
    var options = RelationQueryJsonSerializer.CreateOptions();
    var shapes = requests.SelectMany(r => r.ShapeDocuments)
        .Select(d => JsonSerializer.Serialize(d, options)).Distinct().Select(Json);
    return [..shapes, ..requests.Select(r => Json(RelationQueryJsonSerializer.Serialize(r.DefinitionDocument)))];
});
Console.WriteLine(output);
static JsonElement Json(string value) => JsonSerializer.Deserialize<JsonElement>(value);
