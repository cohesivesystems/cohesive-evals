# Dispatch and delivery contract

All four implementations receive these business rules. The public API uses
logical operations. A later transport binding will specify JSON and HTTP.
Identifiers are case-sensitive nonempty strings. Valid quantities are whole units
from 1 to 1,000,000. Time values are integer UTC minutes. No wall-clock
expiry occurs. The harness uses well-formed inputs and known vehicles and
drivers. A command may target an unknown load. Until the concurrency stage
there is at most one command in flight.

## Stage 1 · Dispatch

The fixture supplies vehicles, drivers, vehicle class requirements and a
driver's current set of qualified classes. A vehicle has one fixed class.
A driver may serve several loads. Only vehicles are reserved. The test
operator can replace a driver's qualifications between commands. This
does not retroactively change an accepted dispatch.

| Operation | Decision and effect |
|---|---|
| Create(load, units, start, end) | Require a new load ID, valid quantity and start < end. Create an Open load with zero delivered units. |
| Assign(load, vehicle, driver) | Require Open and a currently qualified driver for that vehicle class. Reject an overlapping active reservation on that vehicle. Otherwise reserve the window and mark Assigned. |
| Dispatch(load) | Require Assigned and recheck the assigned driver's current qualification. Enter InTransit. A failed recheck leaves the reservation in place. |
| Complete(load) | Require InTransit. Deliver all outstanding units, mark Delivered and release the reservation atomically. Retain the vehicle and driver on the historical load. |

Windows are half open. Two windows overlap when each starts before the
other ends. Adjacent windows may use the same vehicle. Assigned and
InTransit loads reserve their entire window. Open and Delivered loads
reserve nothing. Delivery immediately releases even an overlapping window.
A second assignment to the same load requires a later lifecycle feature.

Command IDs share one namespace across all loads and operations in the
application, including after restart. Each new request uses a fresh ID.
For every well-formed command, durably record the first decision and enough
information to recognize identical requests, atomically with any business
effects. Compare the operation and all argument values, including load ID,
before checking current state or eligibility.

- An identical retry returns the original decision without repeating effects.
- Reusing an ID with a different load, operation or argument returns Conflict
  and leaves the original decision intact. This also applies after rejection.
- Unknown loads, invalid business arguments (including out-of-range units
  and empty windows) and unmet preconditions return Rejected. The application
  must retain that decision. It cannot change a load, reservation, business
  history or search revision. Malformed transport payloads are outside scope.

Successful commands return Accepted with the load's resulting revision,
starting at 1 and increasing by one per successful mutation. Identical
retries return that original revision. Expose the following observations.

- **Load** returns ID, window, original units, delivered units, remaining
  units, status, vehicle, driver and revision. Vehicle and driver are absent
  before assignment. Missing load IDs return absent.
- **History** returns ordered accepted revisions, command IDs, operation
  names and units delivered by each operation (zero for other commands).
  There is one logical entry per accepted command. Internal event count and
  storage layout are unconstrained.
- **Load Search** returns the same public load fields, one row per load,
  including delivered loads. After each command and restart, a verification
  barrier waits for visible committed revisions. Verify the complete set,
  including unchanged loads. No duplicate logical effects or regression of
  a visible revision is allowed. Physical retries are permitted.

On restart, preserve PostgreSQL contents only. Before the application signals
ready it must be able to recover a committed command and its decision. Check
search after the same barrier. A bounded timeout will be calibrated on all
references before freezing. A worker that cannot launch is scored separately
from a running worker that violates the agreed recovery deadline.

## Stage 2 · Author request

A consignee can receive a load in several installments. Add
RecordDelivery(load, units). Accept a positive whole quantity up to the
remaining amount only while InTransit. Record that increment in history
and update Load Search. While any quantity remains, keep the load in transit
and the vehicle reserved. On exact exhaustion, perform the same completion
and release as Complete. Existing clients can still call Complete after
partial receipts to deliver just the remainder.

Preserve command identity, restart behavior and all prior business rules.
At every revision delivered plus remaining equals original units, both
terms are nonnegative, and delivered equals the sum of accepted history
increments. A later receipt with identical units and a fresh command ID
is a distinct delivery when otherwise legal.

### Example

Load A has ten units. RecordDelivery(A, 4) leaves six on the vehicle.
A retry under the same command ID leaves six. A new request for seven
is rejected. Another load cannot reserve that vehicle for an overlapping
window yet. Complete(A) records six, leaves zero and frees the vehicle.
Retrying the original four-unit receipt returns its original acceptance
without changing either load.
