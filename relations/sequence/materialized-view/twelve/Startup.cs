
static class Startup
{
    // Close each async state machine over the same types as the Stop update.
    public static void Prepare()
    {
        var view = typeof(Cohesive.Adapters.Postgres.PostgresRootedView<Load, Document>);
        foreach (var name in new[] { "ApplyAsync", "ApplyInTransactionAsync", "Refresh", "ReadOwners" })
        {
            var method = view.GetMethod(name, System.Reflection.BindingFlags.Public |
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance)!;
            if (method.IsGenericMethod)
                method = method.MakeGenericMethod(typeof(Stop));
            System.Runtime.CompilerServices.RuntimeHelpers.PrepareMethod(method.MethodHandle);
            var machine = ((System.Runtime.CompilerServices.AsyncStateMachineAttribute)
                method.GetCustomAttributes(typeof(System.Runtime.CompilerServices.AsyncStateMachineAttribute), false)
                    .Single()).StateMachineType.MakeGenericType(
                        view.GetGenericArguments().Concat(method.GetGenericArguments()).ToArray());
            var body = machine.GetInterfaceMap(typeof(System.Runtime.CompilerServices.IAsyncStateMachine))
                .TargetMethods.Single(m => m.Name.EndsWith("MoveNext"));
            System.Runtime.CompilerServices.RuntimeHelpers.PrepareMethod(body.MethodHandle);
        }
    }
}
