using Cohesive.Execution;
using Cohesive.Semantics;

string[] inputs = ["service.json", "process.json"];
var root = Path.GetFullPath(args[0]);
IEnumerable<string> declared = inputs;
if (args is [_, "--packages"])
{
    var packages = Directory.EnumerateFiles(Path.Combine(root, "packages"), "Cohesive*.nupkg")
        .Select(file => Path.GetRelativePath(root, file));
    declared = inputs.Append("packages.lock.json").Concat(packages);
}
else if (args.Length != 1)
    throw new ArgumentException("Expected a bundle directory and optional --packages");
SemanticWorkspaceExport.Write(root, "workspace.json", declared, "atomic-reader/v1",
    _ => inputs.Select(name =>
    {
        var json = File.ReadAllText(Path.Combine(root, name));
        if (!ExecutionDefinitionJsonSerializer.TryDeserialize(json, out var document).IsValid)
            throw new InvalidDataException(name);
        return document!;
    }).ToArray());
