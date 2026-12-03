# Ranked picking on the cumulative order lifecycle

[Task #104](https://github.com/cohesivesystems/cohesive-evals/issues/104) · [Participant request](task.md) · [Page oracle](page_oracle.py) · [HTTP and SQL checks](qualify.py)

Each of the three participants starts with its own upgraded database from step 2. The same legacy order is cancelled with one unit shipped, two credited and nine available. The participants inherit the public warehouse writer tables. Their implementation strategy remains open.

The deterministic qualification fixture contains 120 added orders. It puts two Unicode identifiers at the 50th-place tie, reduces physical stock below a repeated SKU's combined demand, moves a ranked order across locations and grants a held order its allowance in two increments. The cancelled legacy order and its inventory credit must survive restart. The inherited conventional host fails the first complete-page comparison with HTTP 404.

Each author receives 45 minutes or 100,000 reported model tokens, whichever comes first, using the existing fresh-session driver. Retain the earlier PRs' qualification evidence separately from each new submission's behavior.
