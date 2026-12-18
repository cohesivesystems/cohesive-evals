# Materialized Load Search in Lean and Rust

[Stage 1](../README.md#1-build-the-paged-load-index) passed MV-01 through
MV-03 on the [pinned SDK](https://github.com/cohesivesystems/cohesive/commit/db52f669fdda3c6857252e42707b607a750200a2).
The [record](report.json) includes all verdicts, the matched failure, per-build
page sizes and fingerprints. This is a correctness qualification. It makes
no latency or agent-cost claim.

[Search.lean](Search.lean) declares `search : Rooted.Relation Inputs Document`.
Lean checks both the outer fields and the shape of each Stop. The driver key
defines the page unit. The child key breaks sequence ties and must be unique
within each Load. Table aliases and limits appear only at deployment.

The [relational compiler](https://github.com/cohesivesystems/cohesive/blob/db52f669fdda3c6857252e42707b607a750200a2/lean/design/Relational.md)
specializes the query for the existing rooted profile. The new source
location changes the artifact digest, so this qualification builds into
fresh databases. The generic runtime owns acquisition, document assembly,
atomic page commits, promotion and point reads. There is no application Rust
or application SQL. The [bridge](Bridge.cs) implements the scorer's C#
transport contract, starts a fresh process per request and supplies a
fixture-only negative control. Both runs install the same PostgreSQL view
limited to one Stop. Only the mutant binds its child input to that view.
The scorer caught the incomplete document at MV-02 and also at MV-01 and MV-03.

## Observations

The harness stages the stock contract, cases, fixture and write trigger.
[probe.py](probe.py) changes the two storage names and connects the observer
in a disposable copy of the scorer entry point. It reuses the conventional
package lock. The reference and mutation run in separate databases.

SQLx runs outside the Npgsql activity listener. For this disposable PostgreSQL
instance only, the fixture enables JSON statement and disconnect logging.
It reads the server log with fixture administrator privileges, selecting one
fresh session per build. It checks the root scan shape, cursor and bound,
takes each batch of root keys from the document insert parameters and the
requested owners from the child query, and checks for a commit before the
next scan. The scorer independently reads stored documents and compares all
keys and ordered fields against the fixture. Unknown SQL or bind encodings
are unsupported instrumentation. Logged bind parsing is specific to these
alphanumeric fixture keys. Never enable this logging on production data.

Across nine successful builds, the scorer observed 28 nonempty batches and
28 bulk Stop reads. At size two the seven roots produced batches of 2, 2, 2
and 1. The separate overflow case left only A and B9 staged with the cursor
at B9 and no published document. A fresh process could read the successful
build with all three source tables renamed.

The fixture also starts MongoDB for parity with the shared suite. The
application uses only PostgreSQL at this stage. Facility hydration, change
delivery, fan-out, stage-five recovery and Carrier maintenance remain ungraded.

## Reproduce

Run from the evals repository root with Python 3.13, .NET 10, Docker, Rust
and the Lean toolchain available. The SDK checkout must contain the pinned
commit. Both output directories must be new. The build uses a Git archive
so local SDK edits are excluded.

```sh
export PYTHONPATH=.
task=relations/sequence/materialized-view/lean-rust
docker pull postgres:17.10-alpine3.24
docker pull mongo:8.0
python3.13 "$task/prepare.py" /path/to/cohesive /tmp/load-search-sdk
python3.13 "$task/probe.py" /tmp/load-search-sdk /tmp/load-search-result
python3.13 -m unittest discover -s "$task" -p test_evidence.py
```

The probe writes `report.json` only after both cases qualify. Failure
diagnostics and build logs stay in the chosen output directory. The last
command checks the committed report offline.
