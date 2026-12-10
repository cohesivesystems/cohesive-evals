# Reproduce the guide comparison

## Audit without Docker or model calls

Run from the repository root. The audit checks the starting files, prompt, database, model, tools and image against the prepared environment. It replays every token update, validates the final dump and reconciles the reviewed actions to completed commands. It also hashes each evidence file. It reads the frozen grades without executing participant code.

```sh
d=cross-layer/order-fulfillment/full-stack/driver
export PYTHONPATH="$PWD:$PWD/$d"
out=$(mktemp -d)
python3.13 "$d/discovery_report.py" "$out/report.json"
cmp "$out/report.json" "$d/evidence/discovery-01/report.json"
python3.13 -m unittest discover -s "$d"
```

[Review labels](review.json) use one-based line numbers in each decompressed events.jsonl.gz. Inspect command text and output to audit the human labels.

- Count whole completed shell responses for guide reads, Cohesive package inspection, SDK documentation and reflection. Include failed calls and mixed commands once. Exclude general file listings, reading application code, building the submitted application and routine test output. Count MCP text separately. Character counts describe recorded output, which can be truncated. They cannot be converted directly to charged tokens.
- A guide read requires the guide heading in output. It shows exposure. Check the submitted patch separately for use of Assurance and Simulation.
- Mark the first attempt to run an authored task test with an assertion, including an invocation blocked by compilation, and the first observed success. Exclude standalone builds, reflection, example-only runs ordinary schema inspection and manual HTTP spot checks without assertions. An integration check may precede an offline run. Success here concerns that invocation alone. Time starts at the first transcript event. Both elapsed time and charged tokens use the next usage update, which may include other actions.
- Review compiler diagnostics for decision kind and property result mistakes. Report an unattempted test separately from a failed invocation.

## Fresh runs

Follow the [prepared environment instructions](../environment-01/REPRODUCE.md) through preparation. Keep the admitted ARM64 image, original ready tree and Linux server. Run the following once to build a separate guide tree and exercise the literal Markdown examples on disposable copies.

```sh
python3.13 "$d/discovery.py" "$scratch/prepared" "$out/guide"
cmp "$out/guide/example.json" "$d/evidence/discovery-01/example.json"
```

For each cell in the [batch table](README.md), set profile to control or guide, stage to remainder or ranked and arm to cohesive or cohesive-mcp. Run four sessions concurrently and wait for all four before starting the next batch. Each session gets a private application copy and database.

```sh
root="$scratch/prepared/$stage"
if test "$profile" = guide; then root="$out/guide/$stage"; fi
python3.13 "$d/author_session.py" "$arm" "$root" "$binary" "$out/runs/$profile/$stage/$arm" \
  "$ready/tools/cohesive-mcp" "$ready/tools/host-only/cohesive-mcp.json" \
  --stage "$root" --calibration-budget --author-image "$image"
```

For independent replay, apply each nonempty submission.patch to a copy of its own starting work directory. Use the [original graders](../budget-02/REPRODUCE.md) with that cell's migration-args.json, resolving SQL paths relative to the reconstructed work directory. Use the original cancellation archive and reference migration for retained checks. Run submitted-tests.json commands only inside a clean, disconnected prepared container with its own restored database. Inspect submitted commands before execution. A fresh author can produce different code.
