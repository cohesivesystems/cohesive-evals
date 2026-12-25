using Cohesive.Integrations.Authoring;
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
    readonly EntityEventSubscription<AcceptedOrder, WarehouseChange>[] subscribers;

    public AmendmentPlanner(Policy policy, Func<string, EntityEventSubscription<AcceptedOrder, WarehouseChange>> subscribe)
    {
        this.policy = policy;
        routes = policy.Routes.ToDictionary(route => route.Key, route =>
            new RequestProviderSelection(route.Value.Select(name =>
                new RequestProviderOffer(name, policy.Capabilities[name], Connection: "stock"))));

        subscribers = policy.Subscribers.Where(s => s.Enabled).Select(s =>
        {
            var subscription = subscribe(s.Id).WhereEquals(e => e.Partner, s.Partner);
            if (s.From is not null) subscription = subscription.WhereEquals(e => e.From, s.From);
            if (s.To is not null) subscription = subscription.WhereEquals(e => e.To, s.To);
            return subscription;
        }).ToArray();
    }

    public Impact Plan(object preview, int quantity, ProposedEntityEvent<AcceptedOrder, WarehouseChange>? proposal)
    {
        if (proposal is null) return new(preview, "NoMove", [], null, []);

        var move = proposal.Fact;
        var account = policy.Accounts[move.Partner];
        var choice = routes[move.To].Choose(account.Required, account.Preferred);
        var choices = choice.Candidates.Select(c => new Candidate(c.Destination.Provider, [.. c.Missing])).ToArray();
        if (choice.Destination is null) return new(preview, "NoProvider", choices, null, []);

        var recipients = subscribers.Where(s => s.MatchesPreview(proposal))
            .Select(s => s.Name).Order(StringComparer.Ordinal).ToArray();
        return new(preview, "Ready", choices, new(choice.Destination.Provider, move.To, quantity), recipients);
    }
}
