# Can the warehouse trust each partner feed?

An operator sees yesterday's missing change even though newer orders have
arrived. Show which changes are still outstanding, how long the oldest has
been waiting and which failures need correction. One paused partner must
not obscure another partner's progress. Continue from the saved
[I7 feeds](../partner-overrides/task.md), including earlier carton issues.

## Source evidence

The warehouse gets a read-only dispatch manifest separately from each
partner's live feed. This lets it see a backlog even while polling is paused.
For this exercise the host supplies a bounded manifest for each configured
live partner. The archive and push channels are outside this report.

Each manifest has an ordered list of pages. Each page has an opaque
`after` token identifying its **end** and a list of changes. A change has
`externalId`, `revision` and `publishedAt` (UTC Unix seconds). The manifest
lists dispatches, including resends and corrections. It says nothing about
acceptance or validity. Use the configured partner as the source identity.
Never sort or parse continuation tokens. The first appearance of a
(partner, externalId, revision) gives its position and publication time.
Positions start at one within each source.

## Operator view

Console GET `/partners/{partner}/coverage` returns 200 with these fields.
Missing credentials return 401, non-console identities 403 and an unknown
partner 404 after authorization.

| Field | Meaning |
|---|---|
| `partner` | Configured source |
| `announced` | Distinct changes in the full dispatch manifest |
| `processed` | Distinct changes through the last durably accounted page, including isolated failures |
| `covered` | Processed changes with no unresolved failure, including changes beyond a gap |
| `through` | Largest position for which every change from one through that position is covered, or zero |
| `lagSeconds` | Age of the oldest uncovered change, including unprocessed dispatches. Zero when all are covered |
| `unresolved` | Open issues in first-dispatch order. Each has `externalId`, `revision`, `reason` and `ageSeconds` |

Read the host clock once per report. All dispatch times precede that clock.
A retry or correction under the same revision never adds a position or
resets its age. A repaired issue stays closed after another bad copy.
A matching live cursor plus open issues still leaves gaps. If the committed
cursor cannot be located in the supplied manifest, return 503. Before any
page commits, processed, covered and through are all zero.

Reporting must work through a restart while the source is unavailable.
A read must never poll a partner, advance progress, retry work or alter
orders, stock, history or issues. Preserve the existing ingestion contracts.

## Host inputs

`Coverage__Manifest` is a JSON object keyed by the configured partner
names. The values are arrays of pages in dispatch order, with unique
nonempty continuations. Each source has at most ten pages in this fixture.
For example, one partner with a single page looks like this.

```json
{"partner-a":[{"after":"live+/=2","changes":[{"externalId":"ext-17","revision":1,"publishedAt":1800000000}]}]}
```

The test host supplies a fixed UTC clock via `Coverage__Now` (Unix seconds).
An operator cannot change the clock or supply a manifest through the API.
Observe stable page boundaries. No concurrent snapshot guarantee is required.
