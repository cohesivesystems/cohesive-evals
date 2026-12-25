# Keep shipping information available during an order repair

Keep the [same recovery requirements](../task.md) and the [ordered stream constraint](../practice.md).
During a maintenance window with writers stopped, support must still be able to read
`GET /orders/{id}/shipping` if the current order is missing or stale. Return the last
committed shipping state, preserve the existing response and permissions, and leave
storage untouched. An unknown order still returns 404. Fail closed on a broken stream.

Use an opening state at cutover. Record shipments and remainder cancellations as
quantity-bearing events. Reconstruct their effects from earlier events without a
second copy of the resulting order. Other changes may use sparse field updates.
The stream determines each new committed order state. Refuse a conflicting projection
or append. Update the projection, stock, receipts and public history atomically
where the existing command requires them. Keep private fields off the public API.
