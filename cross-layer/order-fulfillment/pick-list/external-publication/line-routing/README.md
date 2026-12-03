# Reservation-line impact on published pick lists

Parent: cohesive-evals fb92514. Keep the pick-list query, ordering, 50-row page size, PostgreSQL transaction boundary and Elasticsearch read contract. Locations belong to orders. Both workers observe identical committed source writes. Applications may use the old and new reservation rows and the same order table. The writer supplies no location hints.

## Fixture and independent expectations

Use three locations A, C and U. At each location create 51 eligible packed, unheld orders. Use IDs A01…A51, C01…C51 and U01…U51. Priority is 52 minus the numeric suffix. Every order has one base line requesting one unit of SKU base. Stock of base is one at each location (the existing query evaluates demand per order). Add a second line on A01 requesting one unit of SKU extra. Stock of extra is one at A and C. Begin with no building generation. The expected page at each location is suffixes 01 through 50, in order, with the priorities above.

1. Update the extra line to quantity two in a committed SQL transaction with the worker online. Expect A02…A51. C and U retain suffixes 01…50. Verify the persisted page through the public reader.
2. Stop the worker after step 1 has drained. Reassign that same line, still quantity two, from A01 to C01 and commit. Restart using the same source database and target generation. Expect A01…A50 and C02…C51. U remains U01…U50.
3. Record target document versions for U after baseline and after each step, requiring equality. Compare whole ordered rows for all three keys. Verify the active generation stays unchanged so a rebuild cannot satisfy the test. Use a bounded convergence deadline of 30 seconds per step.

Compute expected rows from the explicit ranges above, independently of either application query or impact planner. Grade missing old-parent refresh, missing new-parent refresh, and unrelated writes with distinct named assertions. Report setup failures separately. Compare where the order-to-location join is declared, what each condition reuses, and which configuration is still application-owned. This fixture qualifies behavior and supports no throughput claim.
