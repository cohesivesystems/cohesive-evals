# Obligation graph

**What must work before a behavior can earn credit?** An obligation is one named behavior that the application must demonstrate. Each [task](TASK-GRAPH.md) adds obligations. All earlier ones on its path stay active. The grader checks them again against the current application.

## A held order

A supervisor authorizes two units. Shipping one should leave one unit authorized. To demonstrate that shipping consumed **newly granted** permission, the application must first grant it successfully. Revoking that permission also depends on the grant. Neither demonstration requires the other.

```mermaid
flowchart LR
  grant["Grant an allowance"] --> consume["Consume it by shipping"]
  grant --> revoke["Revoke it by reapplying the hold"]
  credit["Return unshipped stock once"] --> race["Preserve that rule during a shipping race"]
  upgrade["Upgrade an existing order"]
  balance["Read the reservation balance"]
```

An arrow points from a prerequisite to the behavior it enables. The two disconnected boxes can be tested independently. [Cancellation](full-stack/remainder/task.md) starts with an order that already has two units outstanding and one authorized. Even if a new grant fails today, the evaluator can still check the balance and the stock returned by cancellation. The [domain guide](DOMAIN.md) walks through the numbers.

## Deciding whether to add an edge

If the earlier behavior fails, **can the later one still be demonstrated from an allowed starting state?** If yes, score them independently. Sharing a code path or running two tests in order is insufficient reason to connect them.

- **Chain.** Refreshing the correct top 50 requires a correctly ordered page. Ordering the page requires selecting eligible orders. A failure of eligibility blocks credit for both downstream checks.
- **Multiple prerequisites.** Independent recovery of search and review processing requires both affected pages to be repaired and one review per move. Either failure blocks recovery credit.
- **Independent checks.** An injected duplicate delivery can test idempotence even if the relay cannot restart after a crash. A diagnostic page can test disconnected reads even if backfill failed.

Record any result actually observed. A raw pass earns prerequisite-aware credit only when every prerequisite has credit at that step. Mark a check `masked` only when a missing prerequisite prevented observation. See the [worked scoring example](scoring/README.md#run-the-scorer).

## Complete v1 mapping

The [same manifest](graph-v1.json) supplies both graphs. Under `checks`, each key is an obligation ID and its list names the direct prerequisites. An empty list means independent credit. The two review branches reuse their three IDs, giving 68 distinct obligations across the benchmark.

In the last column, **A → B** means B requires A. A plus sign requires both prerequisites. Follow the task link for the product request.

| Introduced by | Independent | Prerequisite → dependent behavior |
|---|---|---|
| [baseline](full-stack/checkpoint_pair.py) | `inventory.identity`, `inventory.conservation`, `lifecycle.commands` | `lifecycle.commands` → `lifecycle.restart` |
| [partial-release](full-stack/driver/partial-release.md) | `release.upgrade`, `release.grant` | `release.grant` → `release.consume`<br>`release.grant` → `release.revocation` |
| [remainder](full-stack/remainder/task.md) | `cancel.balance`, `cancel.credit-once` | `cancel.credit-once` → `cancel.ship-race` |
| [ranked](full-stack/ranked/task.md) | `pick.eligibility` | `pick.eligibility` → `pick.ordered-top50`<br>`pick.ordered-top50` → `pick.refresh` |
| [historical](full-stack/historical/task.md) | `import.atomic-ticket` | `import.atomic-ticket` → `import.pause-resume`<br>`import.atomic-ticket` → `import.rate-and-freshness` |
| [search-cutover](full-stack/search-cutover/task.md) | `search.backfill`, `search.disconnected-read` | `search.backfill` → `search.live-cutover` |
| [reassignment](full-stack/reassignment/task.md) or [inherited-outbox](full-stack/inherited-outbox/task.md) | `move.both-pages`, `move.unique-reviews` | `move.both-pages` + `move.unique-reviews` → `move.independent-recovery` |
| [partner-reservation](full-stack/partner-reservation/task.md) | `partner.admission` | `partner.admission` → `partner.one-reservation`<br>`partner.one-reservation` → `partner.lost-reply` |
| [payment](full-stack/payment/task.md) | `payment.admission` | `payment.admission` → `payment.one-approval`<br>`payment.admission` → `payment.terminal-decline` |
| [expiry](full-stack/expiry/task.md) | `expiry.replacement`, `expiry.review` | `expiry.replacement` → `expiry.stale-notice` |
| [analytics](full-stack/analytics/task.md) | `report.local-deadline`, `report.held-backlog` | `report.local-deadline` + `report.held-backlog` → `report.late-rebuild` |
| [explanations](full-stack/explanations/task.md) | `assessment.committed-snapshot` | `assessment.committed-snapshot` → `assessment.reason`<br>`assessment.committed-snapshot` → `assessment.immutable` |
| [split](full-stack/split/task.md) | `split.allocations`, `split.local-stock`, `split.move-without-review` | — |
| [warehouse-broker](full-stack/warehouse-broker/task.md) | `broker.envelope`, `broker.duplicate-effect` | `broker.envelope` → `broker.relay-crash` |
| [cosmos-source](full-stack/cosmos-source/task.md) | `cosmos.committed-only` | `cosmos.committed-only` → `cosmos.partition-progress`<br>`cosmos.committed-only` → `cosmos.replay` |
| [predictive](full-stack/predictive/task.md) | `risk.features`, `risk.revision-fence` | `risk.revision-fence` → `risk.outage-age` |
| [optimization](full-stack/optimization/task.md) | `plan.feasible` | `plan.feasible` → `plan.optimal`<br>`plan.feasible` → `plan.atomic-recheck` |
| [lifecycle-suite](full-stack/lifecycle-suite/task.md) | `suite.valid` | `suite.valid` → `suite.clean-baseline` |
| [dispatch-view](full-stack/dispatch-view/task.md) | `view.quantity` | `view.quantity` → `view.live-isolation`<br>`view.quantity` → `view.resync` |
| [action-discovery](full-stack/action-discovery/task.md) | `actions.bounds`, `actions.read-only` | `actions.bounds` → `actions.http-mcp` |
| [shipment-planner](full-stack/shipment-planner/task.md) | `planner.live-tool`, `planner.safe-failure` | `planner.live-tool` → `planner.revalidate` |
| [acknowledged-shipment](full-stack/acknowledged-shipment/task.md) | `shipment.receipt` | `shipment.receipt` → `shipment.original-url`<br>`shipment.receipt` → `shipment.once`<br>`shipment.receipt` → `shipment.stale-rejection` |
