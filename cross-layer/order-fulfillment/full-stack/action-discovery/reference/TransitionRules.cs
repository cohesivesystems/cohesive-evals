using Cohesive.Prelude;
using Cohesive.Transitions.Execution;

namespace Fulfillment.Application;

public sealed class DispatchRules
{
    public IReadOnlyDictionary<string, Func<Order, int, bool>> Commands { get; }

    public DispatchRules(FulfillmentDomain domain)
    {
        var t = domain.OrderTransitions;
        var ship = OfflineTransition.Prepare(t.Ship);
        var grant = OfflineTransition.Prepare(t.ReleaseQuantity);
        var hold = OfflineTransition.Prepare(t.ChangeHold);
        var pack = OfflineTransition.Prepare(t.Pack);
        var unpack = OfflineTransition.Prepare(t.Unpack);
        var submit = OfflineTransition.Prepare(t.Submit);
        var cancel = OfflineTransition.Prepare(t.Cancel);
        Commands = new Dictionary<string, Func<Order, int, bool>>
        {
            ["ship"] = (o, n) => ship.Execute(o, new(n), new("inspect")).Decision.IsAccepted,
            ["release-quantity"] = (o, n) => grant.Execute(o, new(n), new("inspect")).Decision.IsAccepted,
            ["hold"] = (o, _) => hold.Execute(o, new(true), new("inspect")).Decision.IsAccepted,
            ["release"] = (o, _) => hold.Execute(o, new(false), new("inspect")).Decision.IsAccepted,
            ["pack"] = (o, _) => pack.Execute(o, default, new("inspect")).Decision.IsAccepted,
            ["unpack"] = (o, _) => unpack.Execute(o, default, new("inspect")).Decision.IsAccepted,
            ["submit"] = (o, _) => submit.Execute(o, default, new("inspect")).Decision.IsAccepted,
            ["cancel"] = (o, _) => cancel.Execute(o, default, new("inspect")).Decision.IsAccepted
        };
    }
}
