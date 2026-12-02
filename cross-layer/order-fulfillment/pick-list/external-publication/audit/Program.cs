using System.Reflection;
using System.Text.Json;
using Cohesive.Model.Serialization;
using Cohesive.Relations.Authoring;
using Cohesive.Relations.Compilation;
using Cohesive.Storage.Materialization;
using Fulfillment.Application;

// Inspect the exact authoring method from the evolved host without copying the query into the audit.
var build = typeof(PickList).GetMethod("BuildQuery", BindingFlags.Static | BindingFlags.NonPublic)
    ?? throw new MissingMethodException(typeof(PickList).FullName, "BuildQuery");
var query = (RelationQuery<string, Pick[]>)build.Invoke(null, null)!;
var compiled = RelationQueryStaticCompiler.Compile(query.CompilationRequest);
if (!compiled.IsSuccessful)
    throw new InvalidOperationException(string.Join("; ", compiled.Diagnostics));
var terminal = compiled.Plan!.RequirementGraph.Outputs.Single(output => output.Field is null);
var stage = "define";
try
{
    var builder = Materialization.Define(new("audit/location-pick-list"), query.CompilationRequest, terminal.Id);
    stage = "build";
    var declaration = builder
        .WithUpdatePolicy(new(MaterializationSynchronizationMode.All, MaterializationConsistencyKind.BaselinePlusCatchUp,
            MaterializationIdempotencyKind.StableOutputIdentityAndVersion))
        .WithBoundedRelationBaselineCatchUpSources(100, 1048576, 100, 1048576)
        .WithGenerationalIndexTarget(100, 1048576)
        .WithFailurePolicy(new(3, MaterializationFailureDisposition.Stop))
        .WithFreshnessPolicy(new(maximumLagMilliseconds: 2000))
        .WithProvenance(new(new("eval/pick-list", "1"), new("location-pick-list"), DocumentOrigin.Generated))
        .Build();
    stage = "prepare inverse impact";
    declaration.Prepare(new(new("audit/location-impact"), [MaterializationImpactStrategyKind.InverseTraversal], 100, 1048576));
    Console.WriteLine(JsonSerializer.Serialize(new { stage, terminal = terminal.Id.Value, admitted = true }));
}
catch (Exception error) when (error is ArgumentException or InvalidOperationException or NotSupportedException)
{
    Console.WriteLine(JsonSerializer.Serialize(new { stage, terminal = terminal.Id.Value, admitted = false,
        type = error.GetType().Name, message = error.Message }));
}
