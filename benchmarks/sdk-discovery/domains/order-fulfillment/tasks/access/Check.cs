using Cohesive.Api.Services;
using Cohesive.Identity;
using Cohesive.Prelude;

var operation = new ServiceTransitionOperation("cancel", new(new("orders"), new("order")),
    new(new("order/cancel"), new("1"), new("sha256", "test/v1", new string('a', 64))), [new("orders.cancel")]);
var tenant = new ScopeRef("north", "tenant");
var user = new PrincipalRef("sam", PrincipalKind.User);
var grant = new IdentityScopeGrant(user, tenant, ["orders.cancel"], "test");
Task<bool> Try(PrincipalRef actor, params IdentityScopeGrant[] grants) =>
    Solution.Allowed(OperationContext.Create().WithIdentityContext(new IdentityContext(actor,
        EffectiveScope: new([tenant], ScopeSelectionMode.Single, ScopeSelectionSource.Ambient),
        Grants: [..grants])), operation);
Check("holder", await Try(user, grant));
Check("different-user", !await Try(new("pat", PrincipalKind.User), grant));
Check("selection-only", !await Try(user));
Check("different-tenant", !await Try(user, new IdentityScopeGrant(user, tenant with { Id="south" }, ["orders.cancel"], "test")));
Check("expired", !await Try(user, new IdentityScopeGrant(user, tenant, ["orders.cancel"], "test", DateTimeOffset.MinValue)));
Check("different-permission", !await Try(user, new IdentityScopeGrant(user, tenant, ["orders.read"], "test")));
