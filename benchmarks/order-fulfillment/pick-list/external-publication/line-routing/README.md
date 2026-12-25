# Reservation-line impact on published pick lists

Parent: cohesive-evals fb92514. Keep the pick-list query, ordering, 50-row page size, PostgreSQL transaction boundary and Elasticsearch read contract. Locations belong to orders. Both workers observe identical committed source writes. Applications may use the old and new reservation rows and the same order table. The writer supplies no location hints.

## Fixture and independent expectations

Use three locations A, C and U. At each location create 51 eligible packed, unheld orders. Use IDs A01…A51, C01…C51 and U01…U51. Priority is 52 minus the numeric suffix. Every order has one base line requesting one unit of SKU base. Stock of base is one at each location (the existing query evaluates demand per order). Add a second line on A01 requesting one unit of SKU extra. Stock of extra is one at A and C. Begin with no building generation. The expected page at each location is suffixes 01 through 50, in order, with the priorities above.

1. Update the extra line to quantity two in a committed SQL transaction with the worker online. Expect A02…A51. C and U retain suffixes 01…50. Verify the persisted page through the public reader.
2. Stop the worker after step 1 has drained. Reassign that same line, still quantity two, from A01 to C01 and commit. Restart using the same source database and target generation. Expect A01…A50 and C02…C51. U remains U01…U50.
3. Record target document versions for U after baseline and after each step, requiring equality. Compare whole ordered rows for all three keys. Verify the active generation stays unchanged so a rebuild cannot satisfy the test. Use a bounded convergence deadline of 30 seconds per step.

Compute expected rows from the explicit ranges above, independently of either application query or impact planner. Grade missing old-parent refresh, missing new-parent refresh, and unrelated writes with distinct named assertions. Report setup failures separately. Compare where the order-to-location join is declared, what each condition reuses, and which configuration is still application-owned. This fixture qualifies behavior and supports no throughput claim.

## Results

Both conditions passed all three observations, comparing 450 ordered rows per condition. After the quantity change A02 led A. After the offline move A01 returned and C02 led C. U kept the same document version after both changes and the active alias stayed on pages-g1. The verifier checks U after committed publication work drains. Baseline versions of U were 1 in EF and 2 in Cohesive because the existing harness prepopulates generation one and the native worker runs its own initial baseline. [Observed results](results.json)

The conventional [trigger](../controlled/state.sql) joins the old and new order IDs to orders and enqueues distinct locations in the source transaction. EF owns the ranked read query. The Cohesive [registration](../pages/cohesive/Publisher.cs) supplies the writable reservation table and parent read view. The SDK derives the foreign key, parent join key and page key from the existing relation. The older callback remains for the separate image-routing audit. The hosted line-routing path uses no application lookup callback.

The tested SDK supports one inner equality to a fixed parent whose input filter establishes the page key. Concurrent changes to the parent are outside this contract. The 153-order fixture establishes routing and recovery behavior.

## Reproduce

Build the two hosts and page binaries using the [controlled build instructions](../controlled/README.md#reproduce) from this revision. Run the verifier with a fresh output directory:

```sh
PYTHONPATH=. "$py" "$p/line-routing/verify.py" "$hosts" "$binaries" /tmp/line-routing-observations
```

Here `p` is the external-publication directory and `py` is the Python interpreter with the pick-list requirements.
