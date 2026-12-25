using Cohesive.Execution;
using Cohesive.Model;
using Cohesive.Model.Serialization;
using Cohesive.Processes.Compilation;
using Cohesive.Processes.IR;

CompiledProcessPlan Plan(ProcessCompilationOptions options)
{
    ValueContract text = new(new ScalarTypeRef(ScalarTypeKind.String));
    var definition = new ProcessDefinition(text, text, new("complete"),
        [new ReturnProcessNode(new("complete"), Expr.Const("shipped"))], ProcessRecoveryPolicy.ContinueAttempt);
    var document = ProcessDefinitionDocuments.Create(new("dispatch"), new("1"), definition,
        new(new("warehouse", "1"), new("order/dispatch"), DocumentOrigin.Generated));
    return ProcessStaticCompiler.Compile(document, new ProcessDefinitionValidationContext(interactionContracts: null),
        options).Plan ?? throw new InvalidOperationException("Invalid evaluator plan");
}
Check("supported", Solution.CanDeploy(Plan(ProcessCompilationOptions.Default)));
Check("atomic", !Solution.CanDeploy(Plan(new(ProcessAtomicScopeDemand.WholeDefinition))));
