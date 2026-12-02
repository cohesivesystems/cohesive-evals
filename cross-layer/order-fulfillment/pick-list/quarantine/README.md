# Location-specific SKU quarantine

Start both .NET conditions at merged #77 (`6132390`). On the existing GET, exclude the entire order when any demanded SKU is quarantined at its location. Clearing quarantine restores eligibility subject to the existing rules. Preserve the quantity, ordering, 50-row limit and result shape. Quarantine is a committed stock fact. This evolution adds no public write endpoint.

Use the original 100,000- and 1,000,000-order snapshots. Freeze the expected complete ordered pages before changing the two candidates. Exercise quarantine, refill, simultaneous quarantine at two locations, independent clearance, and clearance while stock is insufficient. Include an eligible mixed-SKU order and duplicate lines. Capture the real HTTP query plan before quarantine, while eight high-priority orders are excluded, and after release. Require 50, 58 and 50 candidates from the priority index respectively and no blocking order sort.

Keep the original query, SDK and EF pins, SQL baseline and oracle available. Compare edits to schema, source mapping, query, response type and endpoint. Use independent candidate commits and the same frozen acceptance criteria. This is a code-maintenance pilot with a shared author and sequential work. Authoring speed and throughput are outside this comparison.
