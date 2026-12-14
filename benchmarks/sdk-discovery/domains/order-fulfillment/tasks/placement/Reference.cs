using Cohesive.Adapters.DurableTask;
using Cohesive.Processes.Compilation;

public static class Solution
{
    public static bool CanDeploy(CompiledProcessPlan plan) =>
        DurableTaskProcessRealizationCompiler.CompileExecutable(plan).IsSuccessful;
}
