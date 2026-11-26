# Load Search Mapping oracle qualification

This package smoke-tests the candidate oracle against ten representative
submissions. It is maintainer-only material and must never be copied into an
agent workspace.

## Contents

- `cases.json` declares the patches and compact expected result for each case.
- `patches/` contains two known-correct solutions, two combined behavioral
  regressions, and four representative gate or integrity failures.
- `observed.json` records the compact result and SHA-256 hash of each applied
  patch from the last successful run.
- `run-qualification.sh` reconstructs each submission in a temporary directory,
  builds it, runs visible tests and the private oracle, and compares the observed
  summaries with `cases.json`.

The patch runner and gate classification are reusable mechanics. The small case
list is intentionally not an exhaustive mutation suite: the six direct
behavioral scenarios are easier to inspect than dozens of task-specific seeded
programs.

## Run

The script requires the pinned .NET 10 SDK, `git`, `jq`, and Python with the
validator from `relations/runner/requirements-test.txt`. Set `PYTHON` to select
a virtual environment interpreter.

```bash
relations/oracle/load-search-mapping/qualification/run-qualification.sh
```

An optional first argument selects the observed-output path. Dependency restore
failure aborts qualification and is never classified as a submission failure.
Application or oracle-adapter compilation failure is recorded as the
contract/build result.

These artifacts qualify the candidate oracle but do not freeze it. COH-59 must
complete the independent conventional baseline review first. If that review
changes a baseline, the applicable patches and observations must be regenerated.

## Portable behavioral replay

Each buildable case also runs the independent [wire scorer](../wire/score.py).
It validates each request and response against [the schema](../wire/schema.json)
and compares the full map of six behavioral check IDs and statuses with the
fresh C# oracle report. The two customer failure inputs contribute to one check.
The contract-build case records null for the unevaluated map. Visible tests and
treatment integrity retain their existing gates.

A binding reads one JSON request from stdin and writes one JSON response with
the same ID to stdout. The map operation returns the native mapper outcome.
The summarize operation also calls the downstream consumer on successful mapping.
Diagnostics go to stderr. A normal domain failure exits zero. Malformed messages,
process failures and timeouts abort replay. To score a different runtime, pass
its executable and arguments directly to `wire/score.py` using the configured
Python interpreter. Only the executable receives the request. Expected results
stay in the private scorer.
