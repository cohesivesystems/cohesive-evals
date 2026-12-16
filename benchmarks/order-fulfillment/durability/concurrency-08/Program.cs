using Fulfillment.Application;
using Cohesive.Processes.Execution;
using Microsoft.DurableTask.Worker.Grpc;
using Grpc.Core.Interceptors;

await FulfillmentApp.Run(args, services =>
{
    if (EvaluationHooks.Enabled("after-admission-commit"))
        services.AddSingleton<IStartupFilter, HoldAdmissionResponse>();
    // A single-service lookup resolves the last unkeyed registration. Leave earlier bindings intact.
    var service = typeof(IAsyncProcessReferenceHost);
    var index = services.ToList().FindLastIndex(s => !s.IsKeyedService && s.ServiceType == service);
    if (index < 0)
        throw new InvalidOperationException("Unsupported recovery observer binding.");
    var original = services[index];
    // Let DI construct, cache and dispose the original host. A private key keeps
    // the decorated host out of the unkeyed IEnumerable and avoids recursion.
    var key = new object();
    if (original.ImplementationType is { } type)
        services.Add(ServiceDescriptor.DescribeKeyed(service, key, type, original.Lifetime));
    else if (original.ImplementationFactory is { } factory)
        services.Add(ServiceDescriptor.DescribeKeyed(service, key, (sp, _) => factory(sp), original.Lifetime));
    else
        throw new InvalidOperationException("Unsupported recovery observer binding.");
    services[index] = ServiceDescriptor.Describe(service,
        sp => new EffectHooks(sp.GetRequiredKeyedService<IAsyncProcessReferenceHost>(key)), original.Lifetime);
    services.PostConfigureAll<GrpcDurableTaskWorkerOptions>(options =>
    {
        var channel = options.Channel ?? throw new InvalidOperationException("Missing scheduler channel.");
        options.CallInvoker = channel.Intercept(new SchedulerHooks());
        options.Channel = null;
    });
});

// Keep the HTTP caller unacknowledged while the scheduler-side post-commit
// barrier is active, even when another worker turn completes the start first.
internal sealed class HoldAdmissionResponse : IStartupFilter
{
    public Action<IApplicationBuilder> Configure(Action<IApplicationBuilder> next) => app =>
    {
        app.Use(async (http, run) =>
        {
            if (HttpMethods.IsPost(http.Request.Method) && http.Request.Path == "/fulfillment")
                http.Response.OnStarting(() => Task.Delay(Timeout.InfiniteTimeSpan, http.RequestAborted));
            await run();
        });
        next(app);
    };
}
