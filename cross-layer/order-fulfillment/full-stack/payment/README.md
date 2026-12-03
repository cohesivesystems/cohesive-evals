# Authorize a partner-reserved order

[Issue #114](https://github.com/cohesivesystems/cohesive-evals/issues/114) · [Product request](task.md) · [Independent processor](processor.py) · [Behavioral checks](verify_payment.py)

This fork starts with the actual order and external reservation from the preceding lost-reply test, three prior warehouse reviews, and the promoted warehouse search index. Each arm's snapshots passed a cold restore with the exact retained provider reference. Only the reserved order identifier is interpolated into the shared author packet. The processor is separately isolated, and callers see its public HTTP API.

The grade races four identical admissions, drops a positive processor acknowledgement after commit, kills the host, and checks the original approval across recovery. A second reserved order receives a terminal decline that survives concurrent replays and restart. The oracle reads both external ledgers independently and checks local revision, prior reviews, local stock and full warehouse pages with their retained physical versions. The inherited application returns 404 on the first invalid amount check. Both native conditions start with the same SDK. The three arms retain the prior 45-minute or 100,000-total-token cutoff.
