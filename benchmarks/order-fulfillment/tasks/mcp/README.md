# Lifecycle checkpoint with semantic MCP

The two Cohesive participant trees contain identical application source, ordinary build tools, package bytes, Assurance, Simulation and exporter guidance. The host registers the read-only semantic server for the MCP arm. Its container mounts that arm's workspace and the verified server binary, with a read-only filesystem and network disabled. The off-arm registration is empty and its package feed excludes the server executable. Coding-agent shell isolation and budget enforcement belong to [the session driver](https://github.com/cohesivesystems/cohesive-evals/issues/30).

[Published SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-b38e6b49) · [SDK transition discovery](https://github.com/cohesivesystems/cohesive/pull/618) · [Admission issue](https://github.com/cohesivesystems/cohesive-evals/issues/98)

## Reproduce

Start with the matched checkpoint from the parent change. Run from the repository root, using fresh output directories. Python 3.13, .NET 10.0.402 and Docker are required.

```sh
root=cross-layer/order-fulfillment/full-stack
export PYTHONPATH=.
python3.13 -B "$root/checkpoint_pair.py" "$out/checkpoint"
host="$out/checkpoint/pair/cohesive"
gh release download eval-sdk-b38e6b49 -R cohesivesystems/cohesive -D "$out/feed"
python3.13 -B "$root/mcp/arm_inputs.py" "$host" "$out/feed" "$out/arms"
python3.13 -B "$root/mcp/smoke.py" "$out/arms" "$out/feed" "$out/smoke"
python3.13 -B "$root/mcp/qualify_hosts.py" "$out/arms" "$host" "$out/qualification"
```

The smoke test launches the released MCP server over stdio, checks every exported subject, inspects shipping, adds an order transition and changes a shipping guard in a disposable copy and confirms the restored source reproduces the original snapshot ID. The matched checkpoint grader exercises the application binaries against PostgreSQL and independently graded offline sequences. The qualification copies attach evaluator tests only after checking their starting files against the participant manifest.

The export covers domain subjects and queries. Ordinary HTTP routes and PostgreSQL runtime behavior have independent integration checks. This is scripted arm qualification. Fresh model transcripts are required to measure authoring effort and actual tool use.
