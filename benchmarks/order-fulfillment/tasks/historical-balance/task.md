# Inspect an earlier order balance

Support needs to answer “How many units could still ship when this order was put on hold?” even if the order has since shipped or been cancelled.

Provide `GET /orders/{id}/revisions/{revision}` to authenticated console operators. For an order with a single fixed reservation, return HTTP 200 and exactly the following JSON fields. For example, at the opening of an order that already shipped one of three units

```json
{"id":"legacy","revision":0,"status":"Packed","held":true,"remaining":2,"released":1,"shipped":1,"cancelled":0}
```

- Number each order independently. Revision 0 is the opening recorded when history began. Each committed change to the visible order fields adds one revision. Preserve those recorded before this upgrade. Rejections, no-ops, failed commits and retries of completed work add nothing.
- Return values as of the requested revision. Units shipped, remaining and cancelled must sum to the original reservation. Released units are part of the remaining balance. The reservation link and quantity are immutable in this workload.
- Missing or invalid credentials return 401. Automated integration credentials return 403, even for unknown orders. For authorized readers use 400 for a malformed signed 32-bit integer and 404 for an unknown order, a negative revision or a revision beyond the retained range. For an existing revision without a single reservation return 409.
- Repeated reads across restart must agree. Leave current order state, stock, history, receipts and pending work untouched. Emit no external effects. Preserve earlier endpoints, permissions and response bodies.
