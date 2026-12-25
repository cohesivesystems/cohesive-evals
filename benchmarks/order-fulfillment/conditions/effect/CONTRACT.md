# Fulfillment service contract

The service manages orders, inventory and one-item fulfillment in a fixed local
scope. IDs are case-sensitive opaque strings. Quantities are signed 32-bit
integers; stored available stock is nonnegative. JSON property names use camel
case. All calls use the same host-provided local identity; request JSON cannot
select a tenant or principal. This is a local application, not an authentication
example.

## Public HTTP interface

| Request | Response |
|---|---|
| POST /orders | 201 {id}; creates a Draft order. |
| GET /orders/{id} | 200 {id,status}, or 404. |
| GET /orders/{id}/details | 200 {id,status,reservations}, or 404. Each reservation is {id,sku,quantity,availableStock}. |
| GET /orders/{id}/availability | 200 array of {reservationId,sku,quantity,availableStock}, or 404 for an unknown order. |
| GET /inventory/{sku} | 200 {sku,available,maxPerOrder}, or 404. |
| POST /orders/{id}/submit | Draft becomes Submitted and returns 200 {id,status}; Cancelled returns 409 {code: "OrderCancelled"}; other non-Draft returns 409 {code: "OrderNotDraft"}; unknown order returns 404. |
| POST /fulfillment | Body {requestId,orderId,sku,quantity}; 202 {operationId,resultUrl} on admission. |
| GET /fulfillment/results/{operationId} | 202 while pending, 200 {status,outcome} after domain completion, 500 {code: "ExecutionFailed"} after execution failure, or 404 for an unknown operation. |

An order with no reservations has empty arrays. Reservation arrays are ordered
by .NET ordinal (UTF-16 code-unit) reservation ID. Direct submission does not reserve inventory or
create a reservation. Read views reflect current inventory, not historical stock.

Malformed JSON, absent fields, blank identifiers, and out-of-range integer
encodings return 400 before admission. A zero or negative quantity is valid JSON
input but causes a domain rejection. Descriptive error text is not a contract;
409 domain/identity codes are. JSON schemas are in schemas.json.

Both details and availability reads allow at most 1,000 reservations and
1,000,000 bytes of their compact UTF-8 JSON response (using the default .NET web
JSON escaping). Exactly these limits are accepted. Exceeding either returns
422 {code: "ReadResultTooLarge"}, without a partial result. Limits apply to
each endpoint’s own response, after materialization; they do not promise a
database-memory or streaming bound.

## Fulfillment behavior

Exact duplicate requestId and input return the original admission and retained
result for the lifetime of this host. A reused requestId with different input
returns 409 {code: "RequestIdentityConflict"} and starts no work. No failed
operation is retried under the same identity. The host retains at most 1000
admitted requests; additional new identities receive 503 without admission.
Existing identities remain replayable at capacity.

For a new request, the first applicable rule wins:

1. Unknown order: OrderMissing.
2. Existing reservation with the same order, SKU and quantity, with a Submitted
   order: ReservedAndSubmitted without writes. Other existing reservations:
   ReservationConflict without writes.
3. Unknown SKU: InventoryMissing.
4. Nonpositive quantity: InvalidQuantity.
5. Quantity above maxPerOrder: QuantityLimitExceeded.
6. Insufficient stock: InsufficientStock.
7. Cancelled order: OrderCancelled. Other non-Draft order: OrderRejected.
8. Otherwise decrement stock, submit the order, and create one reservation with
   ID equal to the order ID: ReservedAndSubmitted.

ReservedAndSubmitted returns {status: "Submitted", outcome: "ReservedAndSubmitted"}.
Every other listed outcome returns status Rejected. Completed domain rejections
leave inventory unchanged and create no reservation. Earlier stock changes must
be compensated if a later domain decision rejects. Physical failure is an
execution failure and does not assert rollback. Unrelated orders and stock are
preserved. Replayed results do not depend on later state changes.

## Execution and setup

Admission and result retention last only for this host. Client disconnection
cannot cancel admitted work. A single bounded host worker executes admitted
operations. Each mutation and its process-step receipt commit together in
PostgreSQL; the whole sequence is not one transaction. Independent-intent races
and crash recovery are outside this application's declared guarantees.

Inventory and preexisting records can be provisioned before the host starts with
--seed FILE and FULFILLMENT_SETUP=1, against a dedicated empty database. The file
is {orders:[{id,status}],inventory:[{sku,available,maxPerOrder?}],reservations:[{id,orderId,sku,quantity}]}.
Orders may be Draft, Submitted, Packed or Cancelled. Quantities must be positive; referenced orders
and SKUs must exist. There is no seed/reset HTTP route. Failed setup requires a
fresh database; setup is not an application transaction guarantee.

## Per-order quantity limit

Inventory has persistent `maxPerOrder`, initially 2147483647. Inventory reads
and inventory-command responses include this positive signed 32-bit integer.

| Request | Success | Failure |
|---|---|---|
| PUT /inventory/{sku}/quantity-limit with `{maxPerOrder}` | 200 inventory view; changes only the limit | 400 invalid body/value; otherwise 404 unknown SKU |

The body must be an object with a required, non-null `maxPerOrder` JSON number
whose value is an integer from 1 through 2147483647. Numeric strings, booleans,
fractional values and out-of-range numbers are rejected. Integral forms such as
`1.0` and `1e0` have the same meaning as `1`. Property names are case-sensitive;
extra properties are ignored and cannot select identity or authorization.
Malformed/missing bodies and invalid values return 400 **before** SKU lookup,
including for an unknown SKU. Error prose/body for 400/404 is unspecified.
Repeated valid updates succeed. Failed updates write nothing.

For new fulfillment, insert `QuantityLimitExceeded` when quantity exceeds the
limit, after `InvalidQuantity` and before `InsufficientStock`. Return
`{status:"Rejected",outcome:"QuantityLimitExceeded"}` with HTTP 200 at completion.
Direct submission does not use inventory limits. Completed-request replay and
existing-reservation precedence are unchanged. Domain rejection leaves no new
reservation or net stock change; compensation, when used, is exempt from the
limit. Limits on unrelated SKUs remain unchanged.

## Cancellation

Add persistent terminal status `Cancelled` to order summary/details.

| Request | Current status | Response |
|---|---|---|
| POST /orders/{id}/cancel | Draft | 200 summary, now Cancelled |
| same | Cancelled | 200 unchanged summary |
| same | Any other existing status | 409 `{code:"OrderNotCancellable"}`, unchanged |
| same | Unknown order | 404 |

No request body is required or read; an optional body is ignored. Cancellation
changes only order status. Inventory, reservations and unrelated orders remain
unchanged. Cancelled cannot be submitted or reopened.

Direct submit of Cancelled returns 409 `{code:"OrderCancelled"}`. Fulfillment
returns HTTP 200 `{status:"Rejected",outcome:"OrderCancelled"}` at the lifecycle
decision, after all existing inventory rules; other non-Draft states retain their
specified outcomes. Completed rejection has no new reservation or net stock
change. Completed-request replay remains unchanged after cancellation.
