# Hosted indexing replay

Both query implementations ran once at each scale on the workload pinned in #86. EF used the reference worker. Cohesive used the SDK worker and Elasticsearch target from [eval-sdk-6d0a68dc](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-6d0a68dc). See the [operating protocol and reproduction command](../README.md#reproduce).

| Orders and query | 16 cap | 4 cap | Pause | 32 cap | Worst GET p99 (ms) | Worst visibility p99 (ms) |
|---|---:|---:|---:|---:|---:|---:|
| 100000-ef | 13.33 | 3.83 | 0.00 | 23.49 | 25.3 | 329.0 |
| 100000-cohesive | 14.00 | 4.00 | 0.00 | 23.33 | 22.4 | 127.5 |
| 1000000-cohesive | 13.83 | 4.00 | 0.00 | 23.99 | 22.0 | 125.3 |
| 1000000-ef | 13.33 | 3.83 | 0.00 | 22.99 | 13.7 | 342.6 |

Throughput is completed baseline pages/s. Latencies are the worst individual-window p99 across the four settings and the drain through promotion. The windows include 32 scheduled reads/s, 10 committed writes/s and separate visibility polls. All four runs held the paused checkpoint across a kill, caught up writes affecting an already-built page, promoted exactly one generation and passed 1,058 cold page checks. [Per-trial checkpoints and counts](results.json)

The two Cohesive hosting declarations identify the publication and the workload's mutable source. The SDK installs capture, admits live and rebuild work, stores checkpoints, and drives target promotion. The benchmark application still supplies the query, key enumeration, operating endpoints and read response. The [154-line worker](../IndexWorker.cs) and [28-line SQL file](../state.sql) belong to the conventional deployment. This replay establishes equivalent tested behavior. One run per arm and scale does not establish a performance advantage.
