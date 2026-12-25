# Explain a historical picking decision

[Issue #124](https://github.com/cohesivesystems/cohesive-evals/issues/124) · [Product contract](task.md) · [Independent oracle](assessment_oracle.py)

All three fresh participants reached the 100,000-token cap without a source edit. Each returned 404 for the first known assigned order. The two native authors had byte-identical source, packages and ordinary tools. The MCP arm additionally had the nine semantic tools. A pre-dispatch source check caught an earlier native staging directory missing one package. Both native authors started only after the source matched the frozen manifest.

All three completed references persisted the original decision and its supporting evidence. Conventional reused its existing SQL page reader inside a repeatable-read transaction. Cohesive reused the existing typed picking relation inside the same transaction, using the [published caller-owned transaction reader](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-64e9799d). Both use SQL to capture ticket and SKU facts, store the assessed evidence and enforce the immutable key. The indexed page remains available to pickers.

Each reference passed 51 historical assessments, including 24 seeded random commits and 16 captures during concurrent changes to both priority and stock. All six reason codes appeared. Restart and repeated writes preserved each assessment, and two creators racing on the same key obtained the same evidence. The test also checked pre-existing review history and the unrelated warehouse document version.

Two independent oracle unit tests pin hold precedence, summed duplicate lines, missing stock and the 50-order cutoff. Each native reference also explored 54 abstract states and 378 transitions with the bounded model, ran 64 deterministic 32-step schedules through Simulation and Assurance, and caught an intentionally mixed snapshot. The model establishes properties of the bounded protocol; real PostgreSQL, Elasticsearch and HTTP exercise the candidate implementation.

To reproduce, run repair.py with the checkpoint source, arm, output directory and released SDK feed. Pass that source, the corresponding evidence directory and an output filename to verify_assessments.py.
