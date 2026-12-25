# What the existing SDK can recover

Audited [Cohesive 845e9890](https://github.com/cohesivesystems/cohesive/tree/845e98907d4ec59ac3ec497398372ce88ec6654b) from A2. This task asks for an earlier public balance. It does not require repairing an order or changing which representation owns state.

| Facility | What it retains | Consequence |
|---|---|---|
| [Entity audit](https://github.com/cohesivesystems/cohesive/blob/845e98907d4ec59ac3ec497398372ce88ec6654b/src/Cohesive.Storage/EntityAudit.cs) | Opening scalars and ordered, structured before/after values. Summaries are formatted separately. | H1 can replay just the visible fields through a requested change. A redacted field is unavailable. |
| [PostgreSQL capture](https://github.com/cohesivesystems/cohesive/blob/845e98907d4ec59ac3ec497398372ce88ec6654b/src/adapters/Cohesive.Adapters.Postgres/PostgresEntityAudit.cs) | Trigger snapshots coalesced per subject and transaction, ordered by table position. | Positions span subjects and may have gaps. A net no-op can leave a snapshot but no public edit. |
| [Cosmos capture](https://github.com/cohesivesystems/cohesive/blob/845e98907d4ec59ac3ec497398372ce88ec6654b/src/adapters/Cohesive.Adapters.Cosmos/CosmosEntityAudit.cs) | A bounded, validated snapshot prefix for enrolled writers in one partition. | Use the same timeline as PostgreSQL. Opening enrollment and document positions are storage details. |
| [Reconstitution](https://github.com/cohesivesystems/cohesive/blob/845e98907d4ec59ac3ec497398372ce88ec6654b/src/Cohesive.Storage/EntityReconstitution.cs) | A one-based sequence of complete canonical state replacements, checked against entity shape, identity, position and semantic version. | Applying an action does not rerun a transition or resend an effect. Stream position may advance without a semantic version increase. |
| [PostgreSQL history](https://github.com/cohesivesystems/cohesive/blob/845e98907d4ec59ac3ec497398372ce88ec6654b/src/adapters/Cohesive.Adapters.Postgres/PostgresEntityHistory.cs) and [Marten](https://github.com/cohesivesystems/cohesive/blob/845e98907d4ec59ac3ec497398372ce88ec6654b/src/adapters/Cohesive.Adapters.Marten/MartenEntityHistoryStorage.cs) | Row or stream authority, conditional append, full replay or exact checkpoint and tail. Reads target the head. | Event authority supports explicit projection repair. Switching a populated store requires a migration. No public cutoff argument exists on this read path. A2 has no replacement stream for the older orders. |

## Choice for H1

Use the opening plus the first *k* visible changes for revision *k*. Keep the prior field allowlist fixed. Read only the immutable reservation quantity from current details and subtract the historical remaining and cancelled units. Never derive a balance by parsing a summary. The SDK reader returns the complete timeline within its default 1,000-snapshot bound. This small fixture fits. The conventional reference can select a single row from its per-order visible history.

The public revision, semantic observation version, storage position and action correlation ID have separate meanings. Two different orders can have identical balances at different revisions. No history before enrollment can be inferred.

## SDK opportunity

Both bindings need the same small loop to apply public field changes. A typed revision reader could move this loop and the bounds check into the SDK. Its contract should name the visible revision explicitly and expose only the fields selected by the policy. A separate cutoff for full-state replay would need the stream identity, position, replay limits and a checkpoint at or before that position.

## Boundary for H2

A complete order includes a private note omitted by design from public history. Treat recovery as a separate requirement. Start both recovery branches from H1, establish a verified complete baseline and preserve receipts and inventory independently. Compare an open design with a required authoritative stream. Record whether the stream carries replacements, patches or business events. Test that rebuilding twice produces no new credit, audit entry or outgoing work. The Cosmos audit binding supplies no equivalent full-state authority or projection rebuild API.

## Verification

The SDK run covered reconstitution, service history admission and PostgreSQL repository conformance, including real Marten rollback, missing history, authority migration, stale writers and checkpoint bounds. All 82 selected tests passed using two disposable PostgreSQL instances. See [the authority tests](https://github.com/cohesivesystems/cohesive/blob/845e98907d4ec59ac3ec497398372ce88ec6654b/src/Cohesive.Tests/Storage/Conformance/PostgresEntityAuthorityTests.cs) and [the Aspire walkthrough](https://github.com/cohesivesystems/cohesive/blob/845e98907d4ec59ac3ec497398372ce88ec6654b/eng/examples/aspire-first/STATE-AUTHORITY.md).
