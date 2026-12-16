using Cohesive.Execution;
using Cohesive.Semantics;

string[] inputs = ["service.json", "process.json"];
var root = Path.GetFullPath(args.Single());
SemanticWorkspaceExport.Write(root, "workspace.json", inputs, "atomic-reader/v1",
    _ => inputs.Select(name =>
    {
        var json = File.ReadAllText(Path.Combine(root, name));
        if (!ExecutionDefinitionJsonSerializer.TryDeserialize(json, out var document).IsValid)
            throw new InvalidDataException(name);
        return document!;
    }).ToArray());
