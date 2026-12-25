using Cohesive.Integrations.Authoring;
using Cohesive.Transitions.Authoring;
using Cohesive.Transitions.Execution;
using System.Text.Json;

namespace Fulfillment.Application;

internal sealed record Account(string[] Required, string Preferred);
internal sealed record Subscriber(string Id, string Partner, bool Enabled, string? From, string? To);
internal sealed record Policy(Uri BaseUrl, Dictionary<string, Account> Accounts,
    Dictionary<string, string[]> Capabilities, Dictionary<string, string[]> Routes, Subscriber[] Subscribers)
{
    public static Policy Load(IConfiguration config) => JsonSerializer.Deserialize<Policy>(
        config["AMENDMENT_POLICY"] ?? throw new InvalidOperationException("Missing amendment policy."),
        JsonSerializerOptions.Web) ?? throw new InvalidOperationException("Empty amendment policy.");
}

internal sealed record Candidate(string Provider, string[] Missing);
internal sealed record ReservationPlan(string Provider, string Warehouse, int Quantity);
internal sealed record Impact(object Preview, string Status, Candidate[] Candidates,
    ReservationPlan? Reservation, string[] Recipients);

internal sealed record WarehouseChange(string Partner, string From, string To);

internal sealed class AmendmentPlanner
{
    readonly Policy policy;
    readonly Dictionary<string, RequestProviderSelection> routes;
    readonly OfflineTransition<AcceptedOrder, Routing, bool> forecast;
    readonly EntityEventSubscription<AcceptedOrder, WarehouseChange>[] subscribers;

    public AmendmentPlanner(Policy policy, DomainEntity<AcceptedOrder> orders)
    {
        this.policy = policy;
        routes = policy.Routes.ToDictionary(route => route.Key, route =>
            new RequestProviderSelection(route.Value.Select(name =>
                new RequestProviderOffer(name, policy.Capabilities[name], Connection: "stock"))));
        var moved = orders.Event<WarehouseChange>();
        var change = orders.Command<Routing, bool>(t => t
            .Requires((order, next) => order.Warehouse != next.Warehouse, (_, _) => false)
            .Emit(moved.Contract, (order, next) => new WarehouseChange(order.Partner, order.Warehouse, next.Warehouse))
            .Return(true), id: "intake/warehouse-change");
        forecast = OfflineTransition.Prepare(change.Transition);

        subscribers = policy.Subscribers.Where(s => s.Enabled).Select(s =>
        {
            var subscription = change.Subscribe(s.Id, moved).WhereEquals(e => e.Partner, s.Partner);
            if (s.From is not null) subscription = subscription.WhereEquals(e => e.From, s.From);
            if (s.To is not null) subscription = subscription.WhereEquals(e => e.To, s.To);
            return subscription;
        }).ToArray();
    }

    public Impact Plan(object preview, AcceptedOrder order, int quantity, Routing after)
    {
        var move = forecast.Execute(order, after, new("preview/change"));
        if (!move.IsAccepted) return new(preview, "NoMove", [], null, []);

        var account = policy.Accounts[order.Partner];
        var choice = routes[after.Warehouse].Choose(account.Required, account.Preferred);
        var choices = choice.Candidates.Select(c => new Candidate(c.Destination.Provider, [.. c.Missing])).ToArray();
        if (choice.Destination is null) return new(preview, "NoProvider", choices, null, []);

        var fact = move.Decision.Emissions.Single();
        var recipients = subscribers.Where(s => s.Matches(fact))
            .Select(s => s.Name).Order(StringComparer.Ordinal).ToArray();
        return new(preview, "Ready", choices, new(choice.Destination.Provider, after.Warehouse, quantity), recipients);
    }
}
