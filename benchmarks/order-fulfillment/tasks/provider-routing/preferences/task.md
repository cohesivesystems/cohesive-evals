# Honor customer preferences when reserving partner stock

A customer can prefer a stock provider. For a new order, honor that preference
only if its warehouse permits the provider. Otherwise use the warehouse default,
including when the order has no customer, no preference or an obsolete preference.
Two orders in the same warehouse may need different providers.

A change to the customer directory, preferences or permitted routes applies to
new work only. Finish accepted reservations and return stock at the original
account with the original key, even after a lost response or restart. Preserve
the [reservation](../task.md) and [cancellation](../compensation/task.md)
interfaces, deadlines and refusal rules. Do not send either provider additional
customer information. A shopper cannot select a customer or provider through
the reservation body. Ignore extra fields there as before.

## Trusted host inputs

The application starts with the existing PartnerSite and a trusted appsettings.json
snapshot. PartnerRoutes gives each warehouse its guaranteed, permitted default.
PartnerAlternates lists additional permitted providers by warehouse. OrderCustomers
maps exact order IDs to customer IDs. CustomerPreferences maps customer IDs to
preferred provider names. These three additional maps are optional. Missing
entries contribute no alternate, customer or preference. Host identifiers are
nonempty, case-sensitive and unique even ignoring case. Only North and South
are connected. A preference can name a retired provider.

```json
{
  "PartnerRoutes": { "A": "North", "B": "North" },
  "PartnerAlternates": { "A": ["South"] },
  "OrderCustomers": { "example-order": "blue" },
  "CustomerPreferences": { "blue": "South" }
}
```

Here a new reservation for the example order uses South in A and North in B.
The host reloads configuration on restart. Disabling an alternate for new
reservations does not revoke access for reconciliation. Service capability
matching, outage fallback and hard account revocation are outside this step.
