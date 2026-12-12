# Order fulfillment

Use Node 24 or later. Run `npm ci` and `npm test`. Configure a dedicated empty PostgreSQL database through PGHOST, PGPORT, PGUSER, PGPASSWORD and PGDATABASE. Initialize it once with `FULFILLMENT_SETUP=1 node dist/server.js --seed seed.json`, then use `npm start`. The service listens on loopback port 5088 unless PORT is set.

An example seed file is

```json
{
  "orders": [{"id": "example", "status": "Draft", "remaining": 3}],
  "inventory": [{"sku": "widget", "available": 5}],
  "reservations": []
}
```

The [fulfillment contract](CONTRACT.md) describes submission, receipt replay and inventory. Setup also accepts packed and cancelled orders. Remaining quantity defaults to one.

Read shipping state at `GET /orders/{id}/shipping`. POST cancel to cancel a draft, pack to pack a submitted order and unpack to return it to submitted. Hold and release control the shipping hold on a packed order. Ship requires a positive integer quantity within the remaining units and rejects held orders. Unpacking preserves the hold. Shipping the final unit sets the status to Shipped.

The Shipment aggregate in `src/order.ts` defines the order lifecycle. The PostgreSQL adapter calls its decision and evolution handlers while holding the order row lock, then stores the resulting snapshot. The Story test runs the model in memory and checks the emitted events, rejection and final state. This service does not require an Effect Cluster deployment.
