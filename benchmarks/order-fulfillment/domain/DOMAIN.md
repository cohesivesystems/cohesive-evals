# Order fulfillment in five minutes

A customer orders products. The warehouse sets stock aside, prepares the order, then ships it. A supervisor can stop shipping without giving the stock to another customer. The benchmark asks a developer to change those rules while existing orders and clients keep working.

## Follow one order

Suppose the warehouse has ten widgets. Order `legacy` reserves three. That leaves **seven available to promise** to other customers. Staff pack the order and a supervisor puts it on hold. The software is upgraded while the order is in that state.

| Event | Status | Held | Remaining | Released | Shippable now | Available to others |
|---|---|---|---:|---:|---:|---:|
| Open the existing order | Packed | Yes | 3 | 0 | 0 | 7 |
| Authorize two units | Packed | Yes | 3 | 2 | 2 | 7 |
| Ship one | Packed | Yes | 2 | 1 | 1 | 7 |
| Try to ship two, rejected | Packed | Yes | 2 | 1 | 1 | 7 |
| Cancel the remainder | Cancelled | No | 0 | 0 | 0 | 9 |

**Released** is the unused permission to ship while held. We call it the **allowance**. Authorizing two adds permission. Shipping one consumes one unit of permission and one outstanding unit. The other unit still needs permission before both remaining units can ship together.

- **Submitted** orders can be packed. Unpacking returns the order to Submitted and preserves the allowance. Only a **Packed** order can ship. A packed order without a hold can ship all remaining units.
- Applying a hold again revokes the allowance. A full release clears both the hold and the allowance. Shipping the last unit makes the order **Shipped**.
- A **reservation** keeps its original identity and quantity. In the cancellation example, shipped + cancelled + outstanding always equals three. If a second shipment wins the race with cancellation, only one returns to stock and eight are available. Retrying cancellation never credits stock twice.

The [release](../tasks/partial-release/task.md) task starts before the grant. The [cancellation](../tasks/remainder/task.md) task starts after the first shipment. A test can therefore check cancellation even if the application can no longer grant a new allowance.

## What can a picker work on?

A **SKU** identifies a product, such as a widget. A **picking ticket** lists the lines a picker still needs to collect. An **assignment** gives an order a location and priority. Physical stock at a location and the unreserved inventory balance above answer different questions.

The [pick list](../tasks/ranked/task.md) shows up to 50 eligible orders per location, highest priority first, breaking ties by order ID in ordinal order. A packed order needs a complete ticket matching its positive remaining quantity, permission to ship the whole ticket and enough physical stock for each SKU. Two lines for two widgets each need four widgets. Reading a page never reserves stock. In the example above, one unit can ship after the first shipment, but the two-unit ticket cannot appear on the page.

A [split allocation](../tasks/split/task.md) sends some lines to another warehouse. Each site checks its own stock after the whole ticket qualifies. A [reassignment](../tasks/reassignment/task.md) changes which **order** owns a line. Both affected pages may change, and a supervisor gets one review item for that move. Moving a line between sites on the same order creates no such review.

## Which facts can change?

| Concept | What it means here |
|---|---|
| Published view | A stored answer, such as shippable quantity or a search page. Backfill builds it from existing facts. Incremental updates follow committed changes. Resync rebuilds lost data. Cutover switches readers to the new copy. |
| Delivery | An outbox records a change in the same transaction as the business write. A relay can forward it to a broker such as Kafka. Search and reviews each save their own progress. Receiving one change twice must still produce one effect. |
| Payment authorization | The processor approves a future collection or declines it. This is separate from a supervisor authorizing shipment. |
| [Capture and refund](../tasks/settlement/task.md) | Capture collects the approved amount. A refund returns it against the capture receipt. If collection is still being confirmed, staff can queue the refund and recover the receipt before returning the funds. |
| External commitment | A partner reserves inventory or a processor authorizes payment. A lost reply can hide a successful operation. Retrying with the same intent and identifier must recover that result. An expired reservation can require replacement or human review. |
| Discovery and planning | The HTTP API and the product's Model Context Protocol (MCP) tool describe allowed actions. A plan suggests quantities. Execution checks permission again. A durable receipt lets a client look up the outcome after a restart. |
| Decisions and reports | An assessment preserves why an order was offered or skipped at that moment. A daily report can change when late confirmations arrive. Risk estimates predict missed deadlines. An optimizer proposes the most valuable feasible set within a time limit, subject to approval. |

The [task graph](../sequences/TASK-GRAPH.md) shows which changes occur together. Separate branches explore different futures for the same warehouse. The [evaluation glossary](../../../GLOSSARY.md) covers benchmark terminology. This guide previews future requests and stays outside author sessions.
