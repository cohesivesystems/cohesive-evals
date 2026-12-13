# Independent Load Search pilot

One fresh session per stage, provider and implementation gives 24 attempts. Both providers receive the same [cumulative task](tasks.md) and the same [stack-specific observer contract](stack.md) within each implementation. Stage 1 starts from a stub. Later stages start from the previous passing reference, stripped of inactive branches. The contract already reflects the requested stage. The author submits only Search.cs. No edit is required if the previous implementation already meets the new requirement. In particular, Cohesive delegates fan-out and recovery to its adapter. Report unchanged submissions separately.

Each session gets 45 minutes or 60,000 uncached input plus output tokens at the first observed crossing. Cache writes count as new input. Use GPT via Codex and Claude via Claude Code. Each controller has its own built-in overhead and tool interface. Both can build offline, with no service access. Report cumulative correctness, stop reason, tokens, completed shell commands, elapsed time and lines changed relative to the supplied checkpoint. Keep infrastructure, unsupported instrumentation, build and runtime failures separate from named behavioral failures. A single observation per cell cannot establish model rankings or a completion probability.

## Reproduce

Use Python 3.13 and Docker. Restore the qualified package versions into the local NuGet cache. The author and grader reuse the [pinned controller sources](https://github.com/cohesivesystems/cohesive-evals/tree/dffeb9c76a8ea5c13e38cba1479716d25069fad9/cross-layer/order-fulfillment/full-stack/driver) from the fulfillment branch. From the repository root, with that commit available locally, prepare a temporary driver directory and enter the pilot directory.

```sh
out=$(mktemp -d)
git archive dffeb9c76a8ea5c13e38cba1479716d25069fad9 cross-layer/order-fulfillment/full-stack/driver | tar -x -C "$out" --strip-components=3
export PYTHONPATH="$out/driver"
cd relations/sequence/materialized-view/pilot
python3.13 grade.py "$out/calibration" Conventional 1
```

For live turns, use authenticated Codex and Claude Code clients, the Linux Codex exec server for the Docker architecture, and the controller's offline uv cache for mcp 1.30.0. Live turns send the prompt and author-visible content requested by the model to its provider. Keep dispatches, raw controller logs and workspaces outside Git. Use a new directory for every attempt.

```sh
python3.13 author.py "$out/turn" gpt Conventional 1 --binary "$EXEC_SERVER"
python3.13 grade.py "$out/grade" Conventional 1 --source "$out/turn/submission.cs"
```

Use claude in place of gpt without the binary argument. Repeat for Cohesive and stages 1 through 6. The grader rebuilds from evaluator-owned files and the frozen submission in a separate disconnected container with fresh PostgreSQL and MongoDB. The author cannot access that container or the private scorer. As in qualification, the scorer and submitted code share a .NET process during grading. This design assumes cooperative submissions.
