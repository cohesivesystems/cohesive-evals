# Reserve with a partner

[Issue #112](https://github.com/cohesivesystems/cohesive-evals/issues/112) · [Author packet](task.md) · [Independent provider](provider.py) · [Held-out checks](verify_partner.py)

Each arm inherits three reassignment reviews, its existing PostgreSQL database and its active warehouse index. The setup runs the previous integration checks before taking both snapshots, restores them into fresh stores, then compares the retained reviews, full pages and physical document versions. Both native arms have the identical Integrations package from the current development release in the offline feed. The available ingestion compiler lowers declarations into processes. Its documentation explicitly leaves external delivery and recovery guarantees to the realization.

The conventional, Cohesive and Cohesive + MCP arms retain the preceding model, tools and 45-minute or 100,000-total-token budget. Each gets its own real HTTP vendor with an independent ledger. Published application requirements describe idempotency keys and vendor lookup. Only the grader can read the provider database and arrange for the first successful commit to lose its reply. It then kills the application, releases the provider outage, and checks exact recovery and retained warehouse behavior.

## Fresh session results

Conventional passed the lost-reply and restart scenario with one provider reservation and local revision 1. It implemented a PostgreSQL intent store and a lookup-first HTTP worker. Both native sessions exhausted the budget with empty source patches. Their first failed check was invalid quantity (404 in place of 400). Each original transcript and submission is frozen under its arm.

The first grader incorrectly made lookup unavailable as soon as the fault was armed. This prevented a lookup-first caller from reaching the commit that was supposed to trigger the outage. The first conventional grade is retained. A provider regression test now checks the full 404 → committed but disconnected → 503 → original reference sequence. The corrected grader ran against all three unchanged submissions. Use each arm’s qualified-grade.json for comparison.

## Published SDK and post-session qualification

[SDK #623](https://github.com/cohesivesystems/cohesive/pull/623) binds the declared typed Request and recovery policy to a keyed HTTP lookup and idempotent JSON submission. The development release passed 135 focused Integrations tests. The native repairs reused the frozen conventional participant’s durable intent, polling and completion design. The application declares the provider, stores the stable key and records its receipt. The SDK handles lookup, key escaping, POST, response classification and typed deserialization. Durable hosting and atomic local state remain application responsibilities here.

Both native repairs passed the same provider-commit, dropped-reply, kill and restart checks as the frozen conventional application. Each produced one external reservation and one retained local revision. All three passed an additional deterministic 64-command wire workload with six orders, conflicting submissions, retries and restarts. Each native arm also ran 64 deterministic 32-step Simulation and Assurance schedules. The bounded protocol model explored 12 states and 108 edges and caught a new-key-after-restart mutant. The model describes the protocol and the wire tests exercise the application.

These are development results for one session per arm. The MCP and code-only native participants produced no source edits under the cumulative token accounting. The post-session implementations cannot support an authoring productivity comparison.
