# Discover feasible dispatch actions

A product MCP client and an HTTP client can inspect one committed order snapshot, including the inclusive quantity bounds for shipping or granting an allowance. The product MCP server is available in all three arms. Only the Cohesive + MCP author has development-time semantic tools. [Contract](task.md) · [Issue #132](https://github.com/cohesivesystems/cohesive-evals/issues/132)

All three fresh sessions exhausted the common 100,000-token budget and returned 404 on the first required action read. Their submissions and transcripts are frozen under evidence. Cached input counts against the budget, which each author exhausted in under 30 seconds. These observations give little information about relative ability to implement the feature.

## Development references

Each implementation loads the order once. Conventional asks its existing Stateless-backed Order.Apply whether a command succeeds on the immutable record. Cohesive prepares the actual domain transitions and inspects their decision. The product transport code is shared in these development references. The two quantity commands each accept a contiguous prefix of the positive integers. Both implementations exploit that domain property to find the upper bound by binary search. Applying this approach to a command with holes in its accepted quantities would give incorrect bounds.

For each arm the verifier checked the product MCP handshake, tool listing and tool responses against HTTP and an independent oracle, including unknown orders. It checked 25 writer states and made 211 real command probes. A cached offer to ship one unit became unusable immediately after a hold. Restart retained the warehouse and published view. The inherited view suite also passed 24 committed writer changes, rollback, unrelated tuple preservation and two resyncs per arm. The native bounded model explored 24 states and 144 edges, ran 64 deterministic 32-step schedules through Simulation and Assurance, and detected a stale-offer authorization defect. This is a finite behavioral model. The live verifier separately exercises both application transports and PostgreSQL.

The portable development checkpoint retains business and publication rows. A logical PostgreSQL dump cannot carry the live replication slot. On a disposable restore, both native workers correctly rejected the obsolete cursor. The admitted archive omits the projection's operational ledger data and reboots publication progress against the restored source. Both published quantities were verified after a second cold restore.

Build the independent client in client/Client.csproj. Run reference/build_reference.py against the corresponding admitted source, then verify.py with the resulting source, arm checkpoint folder, output JSON path and arm name. The two oracle unit tests run with python -m unittest test_oracle from this directory.
