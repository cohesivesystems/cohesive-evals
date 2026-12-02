# Typed pick-list replay

The [LINQ-style pick list](linq/PickList.cs) is the latest replay. Its warehouse mapping is reusable across queries, and its grouped All is compiled to PostgreSQL BOOL_AND. Use `--linq` on the build command below with `--reader` on qualification and `--require-ranked --audit-p99` on analysis to reproduce the [qualified replay](linq/README.md).

The original replay uses the same locked G0 Cohesive SDK as the two original hosts. In [PickList.cs](PickList.cs), the Relations DSL groups reservation lines by order and SKU, then left joins physical stock on location, SKU and sufficient units. For each order it compares the number of demand groups with the number of matched stock identities. No reservation produces no group; missing or insufficient stock produces an unmatched group. The final aggregate query orders by priority descending and ASCII order ID ascending, then takes 50. The terminal is a location-wide aggregation query; a rooted materialization is unnecessary.

The graph uses three typed read shapes bound to the existing PostgreSQL data. The G0 order entity and repository mapping stay frozen. The SQL adapter compiles the graph once at startup. Npgsql executes the bound statement at each GET. Two ordinary [source views](sources.sql) expose typed scalar fields and a stable stock identity. They contain no eligibility calculation, aggregation, sorting or limit. The ASCII check enforces the ID ordering contract; integer source fields cast to numeric(28,0) provide the adapter's decimal sum domain for this bounded fixture.

[Original replay qualification](RESULTS.md) · [Ranked compiler replay and paired plans](ranked/README.md)

## Evidence

The original SQL, original measured results, workload, and golden hashes are unchanged. Each replay repetition explains both the original SQL and the [generated statement](compiled.sql) on its own database in two states. In the initial state all 100 local orders qualify. In the shortage state eight of the highest-priority orders lose stock, leaving 92 eligible. The explain command binds parameters using the same SDK and Npgsql calls as the read handler.

From the repository root, after building the original hosts and installing the pilot requirements:

```sh
pilot=cross-layer/order-fulfillment/pick-list
python3.13 -B "$pilot/replay/build.py" /tmp/pick-build /tmp/pick-replay
PYTHONPATH=. /tmp/pick-venv/bin/python -B "$pilot/replay/check_pages.py" /tmp/pick-replay /tmp/pick-controls
PYTHONPATH=. /tmp/pick-venv/bin/python -B "$pilot/replay/qualify_replay.py" /tmp/pick-replay /tmp/pick-replay-runs
python3.13 -B "$pilot/replay/analyze.py" /tmp/pick-replay-runs
```

Use fresh output directories. The load driver runs three serial repetitions at each scale and retains failed observations before exiting nonzero on a failed threshold. Timeouts keep their elapsed client time in the foreground latency distribution; a superseded unobserved change counts as infinite visibility latency. Controls run separately so functional correctness can be assessed even when reads time out under load.
