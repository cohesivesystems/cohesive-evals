# Load Search stop input projection

The largest measured stage on the published SDK was binding the 512 stop records.
The compiled input projector recognized string and decimal CLR properties. The
integer `Stop.Sequence` made the complete stop record ineligible. For every stop,
the fallback read the CLR properties through reflection, built an immutable sorted
field dictionary, and validated it against the shape. Conventional C# grouped
the already-typed stops by load ID. [Input compiler and generic conversion](https://github.com/cohesivesystems/cohesive/blob/5e32033ac367a4c44e02426f3848827a03455138/src/Cohesive/Model/ObservationValue.cs#L61)
· [SDK admission](https://github.com/cohesivesystems/cohesive/blob/5e32033ac367a4c44e02426f3848827a03455138/src/Cohesive.Relations/Execution/RootedInputAdmission.cs)

## Warm time and allocation breakdown

The workload returned 512 loads and 512 stops, with two stops for every other load,
optional equipment, and an unset region. Marks were placed outside the row loops.
Values below average all 18 measured calls in each of four fresh Release processes
per implementation. Process order alternated. Times are instrumented elapsed
milliseconds and allocations are KiB on the calling thread. The stage boundaries
differ because conventional fuses several operations in its load loop.

| Published Cohesive path | ms/call | KiB/call |
|---|---:|---:|
| Bind and validate the stop source, including owner-scoped identities | 0.350 | 456 |
| Build join indexes, resolve relationships, stage and validate output fields, and order child identities | 0.190 | 217 |
| Snapshot, validate and sort roots, including enumeration of the application's root projection | 0.127 | 202 |
| Application orders stops, indexes results and restores input load order | 0.111 | 229 |
| Construct typed DTOs and finish mapping | 0.031 | 74 |
| Application prechecks | 0.013 | <1 |
| Forward-source binding, setup and evaluator construction | 0.011 | 15 |

Conventional spent 0.030 ms and 41 KiB building lookup tables and 0.192 ms and
254 KiB joining, ordering stops, creating DTOs and returning the result. On
Cohesive, stop binding was about 42% of measured service time. Detailed evidence
was deferred on all timed calls. [Per-process results](results.json) · [Raw stage samples](stage-samples.jsonl)

## Integer input reader experiment

The [prototype](int32.patch) compiled a non-nullable CLR `int` property into the
existing `ObservationValue.FromInt64` representation with exact widening. Both
the generic and compiled paths use that integer representation. The existing
slot validator, snapshot ownership, identity checks, fallback and deferred
evaluation remained in use. This experiment used the preceding SDK pin. The [published-reader benchmark](../../README.md#published-integer-input-reader) reports measurements after adoption.

| Whole service, 512 loads | Mean ms/call | Range of process medians, ms | Mean KiB/call |
|---|---:|---:|---:|
| Published SDK | 0.823 | 0.779–0.864 | 1,202 |
| Same-build control, original core source | 0.817 | 0.794–0.844 | 1,202 |
| Prototype with compiled integer input | 0.485 | 0.460–0.507 | 979 |
| Conventional C# | 0.202 | 0.197–0.211 | 295 |

These whole-service runs used the uninstrumented application and SDK, with the timer
and allocation counters in the oracle. Each mode used 40 warm-up samples per size,
followed by nine timed samples, two calls per sample at 512 loads. Four fresh
processes per mode occupied every launch position once. Values summarize the four
process medians. The prior matched run measured a 3.9× conventional advantage.
This run measured 4.1× for the published SDK and 2.4× for the prototype. Against
the same-build control the prototype cut elapsed time by 41%, or 0.332 ms, and
allocations by 19%. That recovered 54% of the elapsed-time gap to conventional.

A second instrumented comparison isolated the stop stage in four alternating
process pairs. Stop binding fell from 0.307 to 0.087 ms and from 448 to 235 KiB.
Timing deltas in the rest of the process also varied, so the counter comparison
and the whole-service comparison are reported separately.

**Next SDK optimization.** Add non-nullable CLR `int` support to
`CompileCompleteScalarProjection`. This enables the existing typed input path
for the common stop record without requiring application changes. The prototype
passed all 1,259 Relations tests. A probe on the actual Load Search shape confirmed
that the published build declined the stop reader and the prototype selected it.
Both produced the canonical observations for `int.MinValue`, −1, 0, 1 and
`int.MaxValue`. Direct rows and deferred evidence matched canonical evaluation
for unset, matching and unmatched regions after replacing an input stop. Production
coverage should retain those checks and the existing getter-error and unsupported
property fallback contracts.

## Reproduction

1. Use SDK commit `5e32033a` and the [qualified evaluation](https://github.com/cohesivesystems/cohesive-evals/tree/c71ca91e01faa744778effc730c383435edc1649/relations/sequence).
   Build the qualified step-six workspaces and Release oracles. Apply the runner
   diff from [the warm benchmark](../mapping-typed-construction.json) to each oracle.
   The application code is identical to the corresponding qualified reference.
2. For the end-to-end comparison, keep both published runners and make two copies
   of the Cohesive runner. Build the core project from the SDK packaging archive
   in Release with the pinned evaluation version and continuous-integration build
   flag. Copy its `Cohesive.dll` into the first copy. Apply [int32.patch](int32.patch),
   rebuild the same project in place and copy the resulting DLL into the other
   copy. Run `dotnet LoadSearch.Oracle.dll --mapping-benchmark` from the respective
   workspace in the launch order recorded in [results.json](results.json).
3. To reproduce the stage measurements, lay out the SDK tree at `sdk/` and the
   two prepared workspaces at `current/workspace/` and `conventional/workspace/`.
   Apply [stages.patch](stages.patch). Rebuild the application oracles, build the
   instrumented Relations project and copy its DLL into the Cohesive oracle output.
   Alternate four process pairs per comparison. The second comparison uses the
   same instrumented Cohesive runner with the published and prototype core DLLs.
4. Read the meter's stderr samples. The final 100 service calls correspond to
   the precheck, 80 warm-up calls, 18 timed calls and the postcheck at size 512.
   Only the 18 timed calls are retained. Each [sample](stage-samples.jsonl) lists
   tick and byte deltas between successive boundaries. Column names and stopwatch
   frequency are in [results.json](results.json). For every timed pair the summed
   deltas fit inside the enclosing oracle time and allocation readings. Every
   process verified the complete output at all three sizes before and after timing.
