# Typed fulfillment host

[SDK PR #647](https://github.com/cohesivesystems/cohesive/pull/647) covers repository binding, typed process results and PostgreSQL mappings. This development replay starts from the same step-zero checkpoint as the original. The original model, database constraints, authorization, process, conventional implementation and independent assertions are unchanged.

| Application C# lines | Conventional | Cohesive before | Cohesive after |
|---|---:|---:|---:|
| Authored | 521 | 807 | 768 |
| Source-generator output | 1 | 160 | 160 |

Removing the local repository resolver saves 22 lines and removing the result decoder saves 12. Convention-based mapping saves another 5, including the new import. The backend stays at 166 lines. The application still chooses the tables, identity overrides, partition, foreign keys, collation, checks, schema policy and authorization. The resulting gap is 247 authored lines, down from 286. This says nothing about authoring time or tokens.

## Qualification

Both versions use the same paired grader. Each condition runs 130 offline lifecycle paths and the persisted pack, hold, release, partial ship and restart checks. Three deterministic PostgreSQL traces cover 180 commands per condition, including replay, identity conflicts and stock conservation. [Comparison evidence](evidence/comparison.json) records source revisions, per-file counts and trace digests. No new authoring session or crash-recovery experiment was run.

## Reproduce

From the repository root, download the packages from the [evaluation prerelease](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-040166bc) into the ignored local feed. The tracked manifest verifies their digests before the locked restore. Use fresh output directories.

```sh
pilot=cross-layer/order-fulfillment/full-stack
gh release download eval-sdk-040166bc --repo cohesivesystems/cohesive \
  --pattern '*.nupkg' --dir "$pilot/checkpoint/typed-host/sdk"
PYTHONPATH=. python3.13 "$pilot/checkpoint_pair.py" /tmp/fulfillment-original
PYTHONPATH=. python3.13 "$pilot/checkpoint_pair.py" /tmp/fulfillment-typed --typed-host
```

For each built application, cloc 2.08 counts C# under `src/Fulfillment.Application` excluding `obj` and `bin`. To count source-generator output separately, rebuild each application with `--no-restore --no-incremental -p:EmitCompilerGeneratedFiles=true` and `-p:CompilerGeneratedFilesOutputPath=<empty absolute folder>`, then count C# in that folder. This excludes ordinary MSBuild scaffolding, application dependencies, suites and graders.
