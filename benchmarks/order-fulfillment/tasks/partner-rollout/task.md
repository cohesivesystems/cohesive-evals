# Apply a new date preference to the approved warehouse

Operations has approved a change for the existing classified orders in the North warehouse's frozen roster. A partner's requested ship date now takes precedence over an eligible planning date. A protected operator promise still wins. Preserve the existing planning eligibility window, exclusions, note preference and all contributions. Leave South unchanged.

A console operator starts or retries the change with POST /warehouses/north/delivery-policy. Return 204 after the complete list has been processed. Reject unauthenticated requests with 401, other roles with 403 and unapproved warehouses with 404. Use the supplied WarehouseRoster entries in order. Each entry has a Warehouse and an OrderId.

Keep serving orders and accepting amendments during rollout. Publish each order independently. Reuse retained data, including changes that arrive before an order switches. A retry after interruption must converge. Each affected order has one new explanation revision under date/v3, even if the displayed date stays the same. Older revisions retain their original rules. Keep the ordinary delivery view and explanation consistent.

Do not reissue inventory or order operations, request a resend, rewind a feed or repeat a completed change. Preserve all previous behavior outside this rollout.
