# P3 · Reserve stock only where the order can be handled

Some stock needs refrigeration, a tamper-evident seal, or both. One permitted
provider must be able to handle the whole order. A customer preference cannot
waive a required service. Choose the preferred eligible provider, then the
eligible warehouse default, then the first eligible alternate in warehouse
order. Never contact an excluded provider to try it out.

When no provider qualifies, return an empty 409 on the existing reservation
POST. Do not create a reservation, contact a provider or change the order.
The reservation GET stays 404. A later request can succeed after a capability
change. Preserve missing-order, validation and cancellation rules.

These restrictions apply at first admission. After acceptance, the same
payload still returns an empty 202 and a different payload still conflicts.
Reconcile and return stock with the original provider and original key even
if no provider would qualify today. Preserve the [preference contract](../preferences/task.md)
and [cancellation behavior](../compensation/task.md), including recovery within
five seconds and protection of unrelated data.

## Host inputs

Two optional maps join the trusted P2 configuration at restart. OrderRequirements
maps exact order IDs to arrays of required service names. PartnerCapabilities
maps provider names to arrays of supported services. Missing entries are empty
sets. Compare nonempty names exactly, ignoring duplicate occurrences and array
order. A provider with no declared services can handle an ordinary order.
Ignore client attempts to set requirements, identity or destination. Keep the
existing provider payloads and public endpoints.

```json
{
  "PartnerRoutes": { "A": "North", "B": "North" },
  "PartnerAlternates": { "A": ["South"] },
  "OrderCustomers": { "example": "blue" },
  "CustomerPreferences": { "blue": "North" },
  "OrderRequirements": { "example": ["chilled", "sealed"] },
  "PartnerCapabilities": { "North": ["sealed"], "South": ["sealed", "chilled"] }
}
```

A new request for this order can be fulfilled by South at A. At B it must
be refused. Outages, quotes, price and quotas are separate evolutions.
