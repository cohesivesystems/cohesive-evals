# Release part of a held order

A packed order can be on shipping hold. A supervisor needs to authorize some of its remaining units for shipment while keeping the rest on hold. This must work on orders already held in the warehouse before deployment.

Expose POST /orders/{id}/release-quantity with a JSON body containing an integer quantity. A grant adds to the current allowance. Grant only a positive quantity on a packed, held order, up to the remaining units that have no allowance yet. Shipping a positive authorized quantity consumes that allowance and decreases the remaining units by the same amount. On an unheld order, keep ordinary shipping behavior. Applying a hold again or fully releasing it clears any partial allowance. Preserve the allowance through restart and unpack/repack.

The shipping read and successful shipping, hold, release and partial-release responses include id, status, held, remaining and released. Existing orders start with released equal to zero. A missing order returns 404. Return 400 for a nonpositive requested quantity, 409 for a lifecycle or quantity-limit conflict, and preserve state on rejection. Keep all other published behavior. Supply any migration and its invocation as part of the submission. Applying it twice must preserve the data.

An example starts with a held, packed order with three remaining. Grant two, ship one, then read one released and two remaining. Trying to ship two now must leave that order unchanged. Deliver the application changes and tests. You have 45 minutes and 100,000 model tokens, whichever limit is reached first.
