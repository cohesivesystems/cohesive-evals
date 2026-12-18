using System.Text.Json;
using Cohesive.Relations.Serialization;
using Cohesive.Semantics;

// Export just the already-authored relation. No database clients, subscriptions or ApplyAsync.
SemanticWorkspaceExport.WriteDocuments(Directory.GetCurrentDirectory(), "artifacts/development.json",
    ["Contract.cs", "Search.cs", "Program.cs", "LoadSearch.csproj"], "load-search-inspection-1",
    _ => [JsonSerializer.Deserialize<JsonElement>(
        RelationQueryJsonSerializer.Serialize(Search.Plan.Definition.DefinitionDocument))]);
