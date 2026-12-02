# Freshness during controlled backfill

Start at #84 (25e1864). Use the same PostgreSQL source, Elasticsearch target, ranked page contract, resource budgets and 32 live warehouse locations. Seed 1,024 additional locations B0000 through B1023 with one packed, released order per location (id equals location, priority 1, one unit of SKU bulk matched by one unit of stock). Preserve the original order count at each scale by reducing historical padding. Every extra page must contain its own order.

Use one application/container for both reader and indexing work. Initialize an active generation, then start an empty replacement. During the operational phases send 32 GET/s and 10 direct committed stock changes/s on the 32 warehouse locations. Toggle shared-SKU quarantine in the frozen order. Grade complete ordered pages with the existing oracle. Record read and commit-to-visible p99 and completed distinct baseline pages/s for each interval. Require GET p99 ≤250 ms, visibility p99 ≤2 s, all observations accounted for, zero bad pages, and a strictly higher backfill rate after raising the budget. Each setting caps baseline pages/s. Allow one in-flight page at a phase boundary.

| Operating point | Observation window |
|---|---|
| 16 pages/s | 6 s |
| 4 pages/s | 6 s |
| Paused | 6 s, no cursor movement after acknowledgment |
| 32 pages/s | 6 s |

Kill and restart the worker while paused. Verify the retained generation and cursor and an additional offline commit. Resume, drain and promote within 10 min. Verify all pages, including changes committed after baseline started, the controls location and unknown location, using a cold reader. Observe the Elasticsearch read alias before and after promotion. Keep the earlier quiescent snapshot and 600-second steady-state gates separate. These short operating windows qualify scheduling behavior and do not estimate production capacity.
