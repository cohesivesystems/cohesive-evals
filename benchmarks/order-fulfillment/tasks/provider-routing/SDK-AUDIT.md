# What binds a request to its provider?

The v1 [reservation reference](../partner-reservation/README.md) has a
durable key and an optional receipt per order. The warehouse is absent
from the intent. Its [Cohesive request](../partner-reservation/repairs/PartnerInventory.cs)
declares recovery with stable identity. The worker binds one HTTP
client at startup. Changing that client's address also redirects every
outstanding lookup. Both providers can independently accept the same key.

## Current SDK audit

- [IntegrationSelection](https://github.com/cohesivesystems/cohesive/blob/9c40c031/src/Cohesive.Integrations/IntegrationSelection.cs)
  resolves scoped profiles and connections and can check policy on a
  retained selection. Re-evaluating a default on retry loses the original
  decision. The host must save the choice with the intent.
- [Request bindings](https://github.com/cohesivesystems/cohesive/blob/9c40c031/src/Cohesive.Integrations/Authoring/IntegrationRequests.cs)
  bind lookup and submission to a client. A client per stable provider
  keeps both operations at the same destination. The host still maps
  a durable provider identity to that client.
- [PostgreSQL delivery](https://github.com/cohesivesystems/cohesive/blob/9c40c031/src/adapters/Cohesive.Adapters.Postgres.Integrations/PostgresDeliveryWorker.cs)
  pins a key for an eligible entity. A pinned key alone cannot protect
  against a connection being repointed to another provider.

## Scope

Keep the archived v1 stacks for this first comparison, including
Cohesive `4709a416`. Distinguish the current SDK audit from the APIs
actually exercised. Routes here are simple site defaults with two fixed
provider identities. The next pressure point is a durable binding that
can explain selection under a policy revision and use the retained
connection on recovery. A revocation might block a new external effect
while still allowing a lookup of an earlier outcome.
