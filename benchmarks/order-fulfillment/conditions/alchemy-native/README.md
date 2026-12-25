# Fulfillment with Alchemy Domain

Use Node 24 with the locked dependencies. Run `npm test` and set PGHOST,
PGPORT, PGUSER, PGPASSWORD and PGDATABASE for a dedicated PostgreSQL database.
Use `node dist/server.js --migrate` on an existing warehouse. For an empty
database use `FULFILLMENT_SETUP=1 node dist/server.js --seed seed.json`.
Run `npm start` on loopback port 5088. See [the HTTP contract](CONTRACT.md).

The Shipment aggregate in src/order.ts owns lifecycle decisions. The single
Effect Cluster runner persists events in PostgreSQL. The order row provides
the shared catalog projection and input from the warehouse and fulfillment
writers. A new SQL revision is imported with a durable command identity before
the next aggregate operation. Row locking serializes projection writes with
SQL writers. Startup revisits previously accessed orders to repair interrupted
projection writes. Native events and the SQL mirror have separate commits.
Run one application host per database. Startup work scales with visited orders.
