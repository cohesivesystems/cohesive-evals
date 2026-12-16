using Cohesive.Execution;
using Cohesive.Identity;

// Negative control compiled only in a disposable copy of the application.
internal sealed class LookupDuringExport : IExecutionDocumentSource
{
    public LookupDuringExport(ICurrentMembershipDirectory directory)
    {
        directory.FindAsync(new("lead", PrincipalKind.User), new("local", "demo"), CancellationToken.None)
            .AsTask().GetAwaiter().GetResult();
    }

    public IReadOnlyList<ExecutionDefinitionDocument> ExecutionDocuments => [];
}
