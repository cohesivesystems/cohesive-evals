# Prefer recent planning dates for expedited orders

A console operator assigns an order to ordinary or expedited service by
posting `{"serviceClass":"ordinary"}` or `{"serviceClass":"expedited"}` to
`/orders/{id}/service-class`. Return 204, 400 for invalid classes, 401
without credentials, 403 to other roles and 404 for missing orders.
The first classification enrolls this order permanently. Preserve the
existing contract on unclassified orders and their historical revisions.

A manual promise always wins. Otherwise only expedited service may use a
planning date, starting at its source timestamp and ending just before
24 hours have elapsed. Fall back to the latest partner date or show no
date if neither qualifies. Leave notes, reservations and stock alone.

Accept an optional positive Unix second `issuedAt` with a planning date.
It belongs to the supplying revision. Unknown times never qualify.
No retry, class switch, unrelated edit or restart refreshes a date.
Changing the timestamp in a retry is a conflict. Store late proposals
and explain why they lost. Keep the existing per-source revision checks.

On classified orders extend the existing explanation with `evaluatedAt`
in Unix seconds and use rule `date/v2`. For an ineligible planning proposal,
omit it from the candidates and add `excluded` to the date decision with
one entry containing `source` equal to `planning` and the first applicable
`reason` of `ordinary`, `unknown-time`, `not-yet-effective` or `expired`.
Omit that list otherwise. The current read samples the clock. Reproduce a
decision using both `?at=<order revision>&asOf=<evaluatedAt>`. Require
both for historical reads of classified revisions. Time passing by itself
never creates an order revision. Keep earlier historical answers unchanged.
