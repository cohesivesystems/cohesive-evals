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
            ["ship"] = (o, n) => ship.CanApply(o, new(n)),
            ["release-quantity"] = (o, n) => grant.CanApply(o, new(n)),
            ["hold"] = (o, _) => hold.CanApply(o, new(true)),
            ["release"] = (o, _) => hold.CanApply(o, new(false)),
            ["pack"] = (o, _) => pack.CanApply(o),
            ["unpack"] = (o, _) => unpack.CanApply(o),
            ["submit"] = (o, _) => submit.CanApply(o),
            ["cancel"] = (o, _) => cancel.CanApply(o)
        };
    }
}
