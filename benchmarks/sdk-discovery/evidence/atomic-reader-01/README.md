# Source-free atomic cancellation reader

[Issue #280](https://github.com/cohesivesystems/cohesive-evals/issues/280) · [SDK #935](https://github.com/cohesivesystems/cohesive/pull/935) · [Reader and scoring](../../atomic_reader.py) · [Evidence](results.json)

Can a reader follow the cancellation POST to the correct transactional operations
and distinguish a rolled-back refusal from an error after commit?

The [qualified cancellation reference](../../../order-fulfillment/campaigns/atomic-04/)
supplied two frozen documents. The [exporter](export/Program.cs) uses the SDK to
create an execution-only workspace. Each ephemeral Codex session received that
read-only workspace, one discovery interface and the same 16-field question.
No application source, database, prior answer, editable files or external network
was available to the reader. The prompt named the interface and supplied the
route template. It did not name the trace command or tool. CLI readers were
directed to start with help. MCP readers received the server inventory.

The primary check is whether the agent reports the ordered reads and transitions,
response policy and rollback semantics. The order transition can return refusal
to the process. The inventory transition propagates refusal and rolls back.
A 409 can also come from the post-commit read. Merely scanning the node array
would reverse the two transitions. The answer key is fixed independently of
the projection. Review the recorded calls to check adherence to the tool-only
instruction. The two exported JSON documents remain mounted for both arms.

## Results

All six gpt-6.2-sol sessions answered all 16 fields correctly. Every CLI
session used help then trace-post. Every MCP session called workspace then
trace_post. The six trace payloads had identical normalized hashes. No file
read commands appeared in the recorded calls.

| Interface | Correct | Median total tokens | Median uncached input + output | Median output | Median seconds |
|---|---:|---:|---:|---:|---:|
| CLI | 3/3 | 48,820 | 13,071 | 307 | 11.15 |
| MCP | 3/3 | 60,440 | 7,257 | 316 | 11.33 |

Total tokens include cached input at each request. The two token measures
rank the tools differently. Charged usage ranged from 3,323 to 13,229 on
CLI and 7,257 to 16,790 on MCP. Cache state was uncontrolled. These small
samples do not establish a cost advantage.

This is a feasibility probe on one route with one model at default effort.
It does not estimate improvement over previous tools, cover unaided feature
discovery or measure the cost of implementing cancellation. The benchmark
controls and SDK are excluded from application LOC. The [application](../../../order-fulfillment/campaigns/atomic-04/)
remains at 1,072 production and 333 test lines.

## Development evidence

Initial calibration used 12,000 charged tokens. Both sessions crossed the
limit before answering and reporting then hit a duplicate budget field.
After separating the fields and increasing both limits to 30,000, one pilot
per interface answered correctly. Those local builds still carried the parent
revision stamp. The scored trials use fresh Release builds stamped 179d1e17.
Each controller turn has a 180-second deadline. The six slots run serially
in alternating pairs. The provider may cache prefixes across ephemeral sessions.
The server advertises tools only. Resource-list warnings during connection
do not affect the tool inventory.

## Replay

From the evals root, set SDK to a checkout of 179d1e17 in cohesive and
EXEC_SERVER to the matching Linux Codex exec-server binary. Use .NET 10,
Python 3.13, the pinned Docker image, and an authenticated Codex controller.
Choose a fresh output directory.

```sh
out="$PWD/.benchmark-runs/atomic-reader-replay"
mkdir -p "$out/bundle"
cp -R benchmarks/sdk-discovery/evidence/atomic-reader-01/export "$out/export"
cp benchmarks/order-fulfillment/campaigns/atomic-04/{service,process}.json "$out/bundle/"
dotnet publish "$SDK/src/Cohesive.Sdk.Cli" -c Release -o "$out/tools/Cohesive.Sdk.Cli"
dotnet publish "$SDK/src/adapters/Cohesive.Adapters.Mcp.Development" -c Release \
    -o "$out/tools/Cohesive.Adapters.Mcp.Development"
dotnet run --project "$out/export" -- "$out/bundle"
for slot in cli1 mcp1 mcp2 cli2 cli3 mcp3; do
    PYTHONPATH="$PWD" python3.13 benchmarks/sdk-discovery/atomic_reader.py \
        "$out" "$EXEC_SERVER" "${slot%?}" "$out/$slot"
done
```

Check stop, observedSnapshot, trace, calls and wrong for every slot. Keep
setup errors, timeouts, trace failures and malformed answers separate from
incorrect fields. Elapsed time covers the model turn and excludes setup.
