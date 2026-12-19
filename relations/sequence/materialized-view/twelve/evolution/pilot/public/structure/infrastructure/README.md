# Conventional Load Search helper study

**The [24-session controlled study](FINDINGS.md) found no overall token saving from inheriting both helper groups.** The earlier analysis below explains why we tested them.

## Earlier evidence

The clearest historical reuse signal was in owner lookup at stage 14. Both separate-reader trials rewrote much of the reverse lookup code while adding the route view. The cumulative submission retained almost all of it. The original stage 12 reader also had a conflict with the written paging instructions. These observations motivated a controlled comparison. They cannot establish how many tokens each helper costs.

The [separate-reader experiment](../README.md) used the same keyed carrier and customer reads for both repeats at each stage. GPT changed the two-query publication read to a single join in five of the six submissions. The [cumulative implementation](../../results/gpt-Conventional-shared-8.cs) already had the join at stage 8. A single statement avoids a cutover between resolving the published generation and fetching the document. The archived sessions do not measure concurrent cutover.

| Task | Owner lines missing, separate trials | Owner lines missing, own | Publication lines missing, separate trials | Publication lines missing, own |
|---|---:|---:|---:|---:|
| 10 · Facility aliases | 2 / 2 | 0 | 3 / 11 | 0 |
| 12 · Cancelled stops | 8 / 14 | 4 | 0 / 3 | 0 |
| 14 · Route summary | 67 / 67 | 1 | 22 / 13 | 3 |

[Line comparison](attribution.py) counts lines appearing once in the starter and nowhere in the submission after trimming indentation and trailing whitespace. It ignores blank lines, standalone comments, braces, repeated lines, additions and moves. A rename can count as a removal. Owner lines include ApplyAsync, owner selection, reverse paging and RefreshDerived where present. Publication covers initialization, published generation selection, document lookup, backfill and cutover. Counts include unsuccessful submissions. The cumulative comparison uses [different starting files](../../sessions.csv), including different forward readers. Only the new controls hold all forward reader code fixed.

- **Stage 10** has almost the same owner helper in both starters. Both already page with RefreshOwners. It provides a check on run-to-run variation with modest changes in query text and branch order.
- **Stage 12** adds cancellation to the ownership rules. Both earlier separate-reader trials changed the derived-owner parameter order. The [written task](../../../../../../pilot/stack.md) specifies key, cursor and limit as parameters 1, 2 and 3. The [reference](../../../../references/Inputs.cs) placed the cursor and limit first in its outer owner query. The [observer](../../../../scorer/Probe.cs) accepts that pattern. The new controls align the reviewed query and its arguments with the task before comparison. Historical starters and grades remain intact.
- **Stage 14** adds a second view. Compare the [first](../results/gpt-Conventional-lookups-14-1.cs) and [second](../results/gpt-Conventional-lookups-14-2.cs) separate-reader solutions with the [cumulative one](../../results/gpt-Conventional-cumulative-14.cs). The reviewed design had a separate RefreshDerived dispatcher with its own paging loop. The inherited version already routed indirect changes through RefreshOwners. Backfill keyset paging itself is the same in both versions.

## Qualified controls

Each stage starts from the preceding qualified reference with the [separate reader](../lookups.cs.txt). The [generator](helpers.py) crosses two changes from the corresponding archived GPT cumulative submission at stages 9, 11 and 13.

| Condition | Owner lookup and reverse paging | Publication |
|---|---|---|
| reviewed | Reviewed, parameter order aligned | Reviewed |
| owners | Inherited | Reviewed |
| publication | Reviewed, parameter order aligned | Inherited |
| both | Inherited | Inherited |

The owner variant includes the inherited dispatch, predicates and key encoding. It tests those choices together. Publication includes the joined document read, command disposal, and the Execute helper for checkpoints and cutover. All variants keep the generic store, source reads, projection, save logic and shared Keys helper. The generator verifies byte equality of those forward blocks across the four starters at each stage.

Before authoring, each of the twelve starters passed the previous stage's isolated PostgreSQL and MongoDB suite and fresh-process readback. The stage 9, 11 and 13 suites have 22, 28 and 34 checks. The [manifest](manifest.json) binds each control to the original, donor, scorer and generated source. Its schedule describes 24 fresh GPT sessions, two per condition. Each trial groups all four variants of a stage and the second reverses their launch order. It contains no author grades.

For analysis, compare each inherited factor with its reviewed counterpart within the same stage, repeat and setting of the other factor. Report charged tokens, uncached input, output, changed lines and correctness separately. Retain failed attempts and unsupported observations. Examine the combined condition for interaction and keep stage 10 visible as a low-contrast comparison.

## Reproduce locally

From the repository root, use the existing public-plan qualification directory as MATRIX and an unused directory as OUTPUT. These commands make no model calls. The output includes the three original lookup baselines for line comparison and the twelve controlled starters.

```sh
study=relations/sequence/materialized-view/twelve/evolution/pilot/public/structure
export PYTHONPATH=".:$study"
python3.13 "$study/infrastructure/helpers.py" "$MATRIX" "$OUTPUT"
python3.13 "$study/infrastructure/attribution.py" "$OUTPUT"
```
