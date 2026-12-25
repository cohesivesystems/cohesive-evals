# Recover orders after accidental loss

Operations can take the service offline for a repair. After this upgrade, if current records for existing orders disappear, recover the last committed state of those orders from the surviving store. This includes private data. The operator supplies only the affected order IDs. Assume a single warehouse, stable IDs, no intentional deletions and no loss of anything else. Keep recovery information private.

Preserve reservation links, balances, action attribution, revision numbers, receipts and permissions. An interrupted change must stay rolled back. A previously successful cancellation must still return the same result on retry. Leave other orders alone. Running the repair twice must produce no further writes.

Do not repeat orders, send messages, create new audit entries or credit stock again during repair. After restart, users must be able to continue working on a recovered order.
