# Evaluation harness

[Codex](codex.py) and [Claude](claude.py) launch isolated authors, validate tool inventories
and enforce [token budgets](budget.py). Both use the [Docker and offline package helpers](sandbox.py).
[Activity](activity.py) classifies shell commands without retaining their contents.
[Scheduling](schedule.py) shuffles matched blocks independently of provider credentials.

[The discovery runner](../../benchmarks/sdk-discovery/trial.py) reads the
[experiment definition](../../experiments/sdk-discovery-v1.json). From the repository root,
print a schedule without starting a model.

```sh
python3.13 benchmarks/sdk-discovery/trial.py --models codex claude
```

The first design fixes the session deadline at 45 minutes and charges uncached input plus
output. Requested effort is optional. An omitted controller override makes the effective
level unknown. Compare providers separately. The integrated fulfillment campaigns keep
their original model, timing, token and checkpoint contracts.

Use the [HTTP client](../http_client.py) for direct host requests. Fulfillment's
[Docker grader](../../benchmarks/order-fulfillment/tasks/driver/grade_release.py) uses loopback
inside the candidate container. The trusted reference runs outside it. Keep raw case results
separate from the [evolution scorer](../evolution.py), which consumes normalized obligations.
