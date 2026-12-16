using Cohesive.Api.Execution.Services;
using Cohesive.Api.Services;
using Cohesive.Prelude;

public static class Solution
{
    public static async Task<bool> Allowed(OperationContext context, ServiceOperation operation)
    {
        var policy = new IdentityServiceInvocationAuthorization("tenant", new("Tenant"));
        return await policy.AdmitAsync(context, operation) is not null;
    }
}
