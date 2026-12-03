# Authorize a partner-reserved order

[Issue #114](https://github.com/cohesivesystems/cohesive-evals/issues/114) · [Product request](task.md) · [Independent processor](processor.py) · [Behavioral checks](verify_payment.py)

This fork starts with the actual order and external reservation from the preceding lost-reply test, three prior warehouse reviews, and the promoted warehouse search index. Each arm's snapshots passed a cold restore with the exact retained provider reference. Only the reserved order identifier is interpolated into the shared author packet. The processor is separately isolated, and callers see its public HTTP API.

The grade races four identical admissions, drops a positive processor acknowledgement after commit, kills the host, and checks the original approval across recovery. A second reserved order receives a terminal decline that survives concurrent replays and restart. The oracle reads both external ledgers independently and checks local revision, prior reviews, local stock and full warehouse pages with their retained physical versions. The inherited application returns 404 on the first invalid amount check. Both native conditions start with the same SDK. The three arms retain the prior 45-minute or 100,000-total-token cutoff.

## Results

The frozen conventional application passed. It reused the partner worker pattern, stored one payment intent per reserved order, reconciled lookup and submission responses, and applied an approval or decline once. The two native sessions reached the token limit with empty patches and returned 404 for the new route. This is one fresh observation per condition.

[SDK #624](https://github.com/cohesivesystems/cohesive/pull/624) adds a typed terminal failure to the prior idempotent JSON binding. The Request declares the failure payload, name and status. Both submit and lookup return the same typed decision. Missing, unreadable and unmapped outcomes remain unresolved. The SDK passed 139 focused tests before publication.

The native post-session repairs retain the conventional scheduling and admission structure. On the identical recovery scenario each implementation had one external authorization, one retained decline, two local revisions of 1, and three pre-existing review items. Each passed the same 64-command real HTTP fuzz workload (two accepted amounts and four declines). The native Simulation and Assurance runs explored 22 abstract states and 198 edges, passed 64 deterministic 32-step schedules, and caught a lost-response mutant that treated a retained decline as an approval. The application-level evidence and model-level checks are separate.
