# Independent fulfillment consumers

Parent 6f6f4f4. Inherit the direct SQL writer, PostgreSQL source, fixed order-to-location associations and Elasticsearch pages. Use the frozen A/C/U fixture and the whole-page oracle from line-routing. A review item records the reservation, old order and new order for every committed reassignment. A quantity change alone produces no review. The author chooses how to capture and deliver changes. This paired development run measures behavior only.

1. Establish A01/C01/U01 as the three leading orders. Change the moving line's quantity to two. Wait for A02/C01/U01. Establish the control version and generation.
2. Roll back a move A01→C01. After both consumers pass a subsequent source transaction, pages and U's version must be unchanged, A and C must have no extra writes, and the review list must be empty.
3. Stop workflow consumption. Commit A01→C01. Before restarting workflow, require A01/C02/U01 and zero reviews. Resume and require exactly one review (moving,A01,C01).
4. Stop materialization consumption. Commit C01→A01. Before resuming materialization, require a second review with the reversed order IDs and the previous pages. Resume and require A02/C01/U01.
5. Exercise restart/redelivery across an acknowledged workflow effect. Commit a second A01→C01 move. Require exactly three review items including two distinct A01→C01 effects, A01/C02/U01 and an unchanged generation and control version. Compare complete rows at each observation. Report the specific replay mechanism and limitations.

Use a 30-second deadline per convergence assertion. An independent writer supplies no location hints. The checks may use consumer progress to establish observation barriers. Keep expected rows and effects independent of those positions.
