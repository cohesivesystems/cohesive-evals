# Shipping service

Use Node 24. Run `npm ci` and `npm test`, then `npm start` with the PostgreSQL connection supplied through the standard PG environment variables. The service expects an existing orders table with id, status, shipping_hold and remaining columns.

Read shipping state at `GET /orders/{id}/shipping` on localhost port 5088. POST pack, unpack, hold, release or ship under the same order path. Supply a positive integer quantity for ship.
