using System.Reflection;
using Cohesive.Semantics;

// Register the participant's locked packages without exporting any task-specific model.
var root = Path.GetFullPath(args.Single());
var version = typeof(SemanticWorkspaceExport).Assembly
    .GetCustomAttribute<AssemblyInformationalVersionAttribute>()!.InformationalVersion;
var packages = Directory.EnumerateFiles(Path.Combine(root, "packages"), "Cohesive.*.nupkg")
    .Select(file => Path.GetRelativePath(root, file));
SemanticWorkspaceExport.WriteDocuments(root, "packages.json",
    ["packages.lock.json", .. packages], version, _ => []);
