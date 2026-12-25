using Cohesive.Prelude;
using Cohesive.Processes.Execution;
using Fulfillment.Application;

// Observe the native host's transition outcome without retrying or changing it.
await FulfillmentApp.Run(args, services =>
{
    var binding = services.Last(s => !s.IsKeyedService && s.ServiceType == typeof(IAsyncProcessReferenceHost));
    var factory = binding.ImplementationFactory ?? throw new InvalidOperationException("Expected host factory");
    services[services.IndexOf(binding)] = ServiceDescriptor.Describe(binding.ServiceType,
        sp => new TraceTransitions((IAsyncProcessReferenceHost)factory(sp)), binding.Lifetime);
});

sealed class TraceTransitions(IAsyncProcessReferenceHost inner) : IAsyncProcessReferenceHost
{
    public async ValueTask<ProcessOperationResult> InvokeTransitionAsync(OperationContext context, ProcessTransitionInvocation invocation)
    {
        var result = await inner.InvokeTransitionAsync(context, invocation);
        if (result.Failure is { } failure)
            Console.WriteLine($"TRANSITION {invocation.Definition.DefinitionId.Value} {failure.Code} {failure.Message}");
        return result;
    }

    public ValueTask<ProcessOperationResult> EvaluateRelationAsync(OperationContext context, ProcessRelationEvaluation evaluation) =>
        inner.EvaluateRelationAsync(context, evaluation);

    public ValueTask<ProcessSignalTargetResult> ResolveSignalTargetAsync(OperationContext context, ProcessSignalTargetResolution resolution) =>
        inner.ResolveSignalTargetAsync(context, resolution);
}
