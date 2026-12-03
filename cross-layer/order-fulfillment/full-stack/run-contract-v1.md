# Development run contract v1

Evaluator reference revision: `1c2da197962bca09a81b47554f363f5a1f4f5b90`. Every repository path below is relative to `cross-layer/order-fulfillment` at that revision unless specified otherwise. This revision is the archive of source artifacts, not a participant checkout.

## Starting behavior and budgets

Use the conventional and Cohesive models produced by `partial-shipping/fixture.py` with the `lifecycle-sequences/replay` locks and corresponding `lifecycle-sequences/reference` patch. The two Cohesive arms use byte-identical source and an identical database seed. At the HTTP boundary both hosts persist status, shipping hold and remaining quantity, and use the original submission contract. The existing `full-stack/checkpoint/host.patch` supplies the Cohesive binding. Matching the conventional host binding and checking both public surfaces is a prerequisite for fresh authoring.

Seed a submitted three-unit order, pack it, hold it, restart the host, and observe held/packed/three remaining through the public reader. A held ship of one must reject without changing state. Qualify the existing 130 offline lifecycle paths and the inventory and request-identity invariants before exporting workspaces.

Use one fresh agent session per arm per new task, carrying the previous application and database. Use 45 minutes and 100,000 model tokens per session, ending on the first limit reached. Record wall time, model tokens, tool calls, exact model and harness version, feedback and final git and database checkpoints. Pin model and tool manifests at dispatch. Give the same ordinary build/test/debug tools to all arms. Expose the qualified semantic server only in the MCP arm. These are proposed development-run budgets; subsequent scored runs use fresh tasks and separate run IDs.

The ranked pick list advertises whole orders a warehouse can finish picking. A partially released held order may ship within its allowance, but cannot occupy a whole-order slot while any remaining units are held. Terminal orders cannot occupy a slot. Check physical stock against outstanding line demand at the warehouse; the admission inventory counter records unreserved units and is not a substitute for physical stock. Pin per-line balances before any multi-SKU partial-shipment task.

## Cumulative oracle inventory

| Contract | Independent reference |
|---|---|
| Submission, identity, stock accounting | `verification/verify.py` and the linked invariant verifier |
| Lifecycle sequences and prior stored state | `lifecycle-sequences/grade.py` (coverage and step function), `full-stack/verify.py` (persisted state and restart only at step 0) |
| Ranked pages and stable ordering | `pick-list/protocol.md`, `pick-list/golden.json`, whole-page comparison at both declared scales |
| Historical load and operational controls | `pick-list/external-publication/controlled/verify.py` |
| Independent subscriber outages and replay | `pick-list/external-publication/independent-consumers/protocol.md` and `verify.py` in that directory |

Retain only obligations already revealed. Freeze each new step's seed, packets, oracle and hashes before allowing its author to begin. Record whether a case checks application behavior or demands an implementation-specific diagnostic. Keep development reference builds distinct from fresh scored sessions.

## MCP admission

PR #23 targets the older G0 fixture. Its scripted tool smoke test alone cannot qualify MCP access for this persisted lifecycle checkpoint. Issue #29 requires a clean preparation, byte-identical participant trees, stdio smoke, independent HTTP/invariant checks and isolation review; #30 tracks the isolated driver. The [lifecycle MCP arm](mcp/README.md) supplies a matched export, a read-only server registration, a real stdio edit-and-restore gate and independent application checks. Agent-driver admission remains under #30.

### Paired checkpoint evidence

Run `PYTHONPATH=. python3 cross-layer/order-fulfillment/full-stack/checkpoint_pair.py /tmp/fresh-v1-checkpoint` from the repository root with Docker and the pinned .NET SDK. The [paired report](checkpoint/evidence-v1/report.json) covers both HTTP hosts, 130 independent offline paths per arm, and the three seeded 60-command inventory traces per arm. The two settled-state invariant traces agree for every seed. The verifier's output references the individual reports and the [grader hashes](checkpoint/evidence-v1/oracle-sha256.json). The G0 report's package metadata describes the original fixture; the effective checkpoint dependencies are the lifecycle replay locks installed by the builder.

For MCP admission, PR #23's participant exporter pins G0 fixture b334d3dc and framework 8be91cec. Its nine-tool scripted smoke evidence is outside this checkpoint. Admission requires a new export of this lifecycle application with identical model and dependency bytes on/off, discovery and freshness checks on that export, and an enforced driver-level tool difference. The lifecycle arm now qualifies application parity and the server independently. The authoring driver must enforce and observe the treatment during fresh sessions. [Integration foundation](https://github.com/cohesivesystems/cohesive-evals/pull/23) · [Driver](https://github.com/cohesivesystems/cohesive-evals/issues/30)
