# Sharing policy decisions across roots

This development experiment compared SDK revision
[f320e8c3](https://github.com/cohesivesystems/cohesive/commit/f320e8c3b728b1524df4ef20b2a6d460ab0e4312)
with a temporary build containing [sdk.patch](sdk.patch). The prototype stores each gap ID with
a reference to shared decision metadata for an impact. It still calls the configured
policy once per impact. Reading the public decision list expands those entries into
records and caches the expanded list. The evaluation packages contain the baseline SDK.

One search over 512 loads produced 171 equipment gaps. For load L0002, the missing
equipment affected equipment number and type through value, correlation and acquisition.
The application policy chose a suppressed null substitution six times. The SDK default
chose unresolved with suppressed reporting. The custom policy supplied the owner's ID
as equipment number and null for equipment type. All 1,026 decisions were active.

| Policy | Caller reads decisions | Baseline ms | Prototype ms | Additional KiB per call |
|---|---|---:|---:|---:|
| Application | No | 15.63 | 15.56 | 53.9 |
| Application | Yes | 16.40 | 16.94 | 110.2 |
| SDK default | No | 16.00 | 16.02 | 68.9 |
| SDK default | Yes | 15.53 | 15.72 | 125.3 |
| Different choices per output and root | No | 15.68 | 16.24 | 124.7 |
| Different choices per output and root | Yes | 15.75 | 15.94 | 148.9 |

The table uses the mean of two fresh-process medians. Each process ran 50 warmups and
24 measured calls on a fixed evidence snapshot. It timed the in-memory interpreter,
including evidence validation, gap analysis, row execution and output policy. The
full-service benchmark separately includes acquisition and nested DTO assembly.
Additional KiB is the difference between the respective means of median current-thread
allocations. Process order was reversed on repetition two.

The application and SDK default policies each used six distinct shared records.
The output- and owner-specific policy used 516. Each experiment produced the same
digest as its baseline across ordered decisions, diagnostics, row values, identity,
lineage and unresolved gaps. The SDK default classified the result as incomplete.
The two explicit policies succeeded. Sharing produced no consistent latency benefit
and raised allocations in all six comparisons. [Raw samples and sample decisions](results.json)

## Reproduction

1. Run the qualified step 6 benchmark described in the [sequence README](../../README.md#runtime-measurement).
   Copy the generated Cohesive workspace and oracle to a temporary directory. Apply
   [probe.patch](probe.patch) there and rebuild the oracle in Release with the usual
   submission root and sequence step 6.
2. Build two copies of the pinned SDK revision in Release, applying [sdk.patch](sdk.patch)
   to the second copy. Copy the oracle output directory for each variant and put its
   corresponding Cohesive.Relations.dll alongside LoadSearch.Oracle.dll.
3. Run each copy with the argument `--mapping-benchmark`. Set `PROBE_POLICY` to
   `application`, `default` or `custom` and `PROBE_READ` to `0` or `1`. Run each
   pair in both orders. Compare digests and callback counts before comparing timing
   or allocations. Distinct template counts were collected separately by counting the
   distinct template object references after policy projection.
