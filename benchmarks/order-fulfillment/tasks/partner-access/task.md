# Separate partner operations from review access

A warehouse now has staff who can send partner requests without seeing the recovery inbox, and reviewers who can inspect incidents without changing orders. The host authenticates callers and supplies their site and permissions for each request.

| Operation | Required permission at this site |
|---|---|
| POST /orders/{id}/partner-reservation | fulfillment.write |
| POST /orders/{id}/partner-expiries | fulfillment.write |
| GET /orders/{id}/partner-reservation | fulfillment.read |
| GET /partner-recovery-reviews | fulfillment.read |

Someone with both permissions can do both jobs. A permission for another site is insufficient. For these endpoints return an empty 401 for a missing or invalid credential and an empty 403 for a signed-in caller without the required local permission. Decide before exposing validation errors, order existence, status or review contents. Callers cannot select their own grants or site. A denied command must leave local and partner state unchanged.

Preserve the existing responses for authorized users, including missing orders, duplicate notices and no-stock reviews. Accepted work must finish through a lost reply and restart even when the next caller is a reader. Concurrent requests must not share permissions. Keep warehouse reviews, picking pages and inventory intact.
