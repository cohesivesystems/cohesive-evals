using System.Reflection;
using Microsoft.Extensions.DependencyInjection;
using System.Text.Json;
using Cohesive.Execution;
using Cohesive.Identity;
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
    var domain = new FulfillmentDomain();
    var process = new FulfillmentProcess(domain);
    var queries = new FulfillmentQueries(domain);
    var requests = queries.Definition;
    // The disposable exporter owns these model instances. Never run the application host
    // or load application assemblies in the MCP server.
    using var services = new ServiceCollection()
        .AddSingleton(domain)
        .AddSingleton("local")
        .AddSingleton<ICurrentMembershipDirectory>(new OfflineMembershipDirectory())
        .BuildServiceProvider();
    var sources = typeof(FulfillmentDomain).Assembly.DefinedTypes
        .Where(type => !type.IsAbstract && !type.ContainsGenericParameters &&
            typeof(IExecutionDocumentSource).IsAssignableFrom(type))
        .OrderBy(type => type.FullName, StringComparer.Ordinal)
        .Select(type => (IExecutionDocumentSource)ActivatorUtilities.CreateInstance(services, type));
    var executions = SemanticWorkspaceExport.ExecutionCatalog(domain, [process], sources);
    var options = RelationQueryJsonSerializer.CreateOptions();
    var entities = domain.Definition.Entities;
    var shapes = requests.SelectMany(r => r.ShapeDocuments)
        .Concat(entities.Select(e => e.ShapeGraph?.Document ?? ShapeGraphDocument.FromGraph(e.StateShape.Graph)))
        .Select(d => JsonSerializer.Serialize(d, options)).Distinct().Select(Json);
    var catalogs = requests.Select(r => r.RelationshipCatalogDocument).OfType<RelationshipCatalogDocument>()
        .DistinctBy(d => d.CatalogFingerprint).Select(d => Json(RelationshipCatalogJsonSerializer.Serialize(d)));
    return [..entities.Select(Cohesive.Transitions.Model.EntityStateDocument.Export), ..shapes, ..catalogs,
        ..executions.Select(d => Json(ExecutionDefinitionJsonSerializer.Serialize(d))),
        ..requests.Select(r => Json(RelationQueryJsonSerializer.Serialize(r.DefinitionDocument)))];
});
Console.WriteLine(output);
static JsonElement Json(string value) => JsonSerializer.Deserialize<JsonElement>(value);

// Bind the service contract without opening the live directory. A lookup during
// model construction is an export error, never an absent membership or a grant.
file sealed class OfflineMembershipDirectory : ICurrentMembershipDirectory
{
    public ValueTask<CurrentMembership?> FindAsync(PrincipalRef actor, ScopeRef scope, CancellationToken cancellationToken) =>
        throw new InvalidOperationException("Offline service export cannot resolve a live membership.");
}
