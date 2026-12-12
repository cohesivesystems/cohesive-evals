# Partial release on Node

This development probe checks whether the existing partial-release grader can run a TypeScript application. All three reference implementations share Fastify, the request validator, transactions, migration and shipping commands. Only the grant decision varies.

| Selection | Code exercised |
|---|---|
| conventional | A plain TypeScript function |
| effect | An Effect computation with a typed rejection |
| alchemy | Alchemy Domain commands, events and rejections with the same pure handlers registered on the aggregate |

The Alchemy probe calls the handlers directly. It does not exercise an event store, platform layer, stories or proofs. PostgreSQL stores snapshots. A passing probe says nothing about relative agent performance. Keep this entire directory outside participant workspaces because it contains the solution.

## Reproduce

From the repository root, with Docker and the [inherited database](../author_database.py) image available locally, choose a new output directory.

```sh
cd cross-layer/order-fulfillment/full-stack/driver
python3.13 -m unittest test_release_oracle test_preview_release
python3.13 preview_release.py /tmp/release-preview-01
```

The Docker build needs registry access on first use. It installs the locked packages with lifecycle scripts disabled. Each disconnected grading container type-checks and compiles a clean source copy. Each receives a fresh restore of the conventional archive. The grader runs the migration twice, with commands and a restart in between. Inspect the per-stack JSON for the image ID, seed digest and individual checks.

The [development replay](../evidence/node-preview-01) used the same 33 named assertions as the [archived .NET submission](../evidence/partial-release-01/conventional/grade.json). The .NET replay used the archived dispatch source hashes, submission patch and conventional seed with `--migrate-only=true`.

## Admission work

- [#165](https://github.com/cohesivesystems/cohesive-evals/issues/165) covers the portable release grader.
- [#166](https://github.com/cohesivesystems/cohesive-evals/issues/166) needs a conventional starting application without partial release. Qualify submission, request identity, inventory conservation and all 130 inherited lifecycle paths.
- [#167](https://github.com/cohesivesystems/cohesive-evals/issues/167) needs separate Effect and Alchemy applications and dependency sets. Exercise native persistence and verification before admitting either condition.
- [#168](https://github.com/cohesivesystems/cohesive-evals/issues/168) tracks author controllers and provider access. Start a fresh session per task, preserve source and database together, and clone the partial-release checkpoint before cancellation and dispatch-view diverge. Ranking follows cancellation. Six conditions by three authors by four changes gives 72 planned sessions, excluding calibration.
