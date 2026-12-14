# Test listener diagnostics

[Issue #201](https://github.com/cohesivesystems/cohesive-evals/issues/201) tracks three submitted suites that chose ports in the PostgreSQL range. The Temporal log shows a collision on 5432. The original Effect failures reported readiness timeouts. [Instrumented replays](../../effect-repeat-01#submitted-suite-failures) reproduced collisions for both Effect suites.

| Frozen suite | Original | Temporary listener change | Diagnostic |
| --- | ---: | --- | ---: |
| Effect Claude 2 | [11/12](../../effect-repeat-01/claude2/tests.json) | [patch](effect-claude2.patch) | [12/12](effect-claude2.json) |
| Effect Claude 3 | [13/14](../../effect-repeat-01/claude3/tests.json) | [patch](effect-claude3.patch) | [14/14](effect-claude3.json) |
| Temporal Claude 2 | [10/11](../conventional-typescript/claude2/tests.json) | [patch](conventional-typescript-claude2.patch) | [11/11](conventional-typescript-claude2.json) |

Each temporary server binds loopback on port zero and sends its actual address to the parent over Node IPC. The parent awaits that message before polling readiness. The change also forwards child output and affects startup timing. These are diagnostic observations. The original failures still count in the [comparison](../results.md).

To reproduce, use the pinned Docker images and reconstruct each submission in a fresh directory as in [test_dynamic_port_replays](../../../full-stack/driver/test_matched_durability.py). Apply the corresponding diagnostic patch with `git apply --unidiff-zero` after the submission patch. Check both resulting file hashes against the diagnostic JSON. Run [author_typescript.grade](../../../full-stack/driver/author_typescript.py) with the reconstructed work directory, dispatch authorImage, tests=True, temporal_image=dispatch.get("temporalImage") and test_timeout=300. The helper builds offline, restores the fixture and starts the prescribed services. No model call is needed.
