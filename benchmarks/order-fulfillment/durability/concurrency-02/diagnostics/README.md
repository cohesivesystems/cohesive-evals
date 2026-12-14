# Conventional .NET Claude follow-up

The [scored run](../conventional/claude/concurrency.json) exceeded the shared 120-second deadline in both supply cases. The first named timeout is the first missing result in poll collection order. It does not count how many operations remained pending. These three supplementary probes use the same [frozen source patch](../conventional/claude/submission.patch), each with a clean staged database and scheduler. They do not replace either scored case.

Each probe sends the same six two-unit requests against 12 units. At the indicated offsets after restart readiness (or acknowledgment for continuous operation), the client reads the six saved URLs once, then queries the [scheduler history reader](../../native-history-01/reader) and PostgreSQL. These reads are successive snapshots. No POST is repeated.

- [Continuous control](continuous.json) returned six HTTP 200s after ten seconds, with six reservations and zero units left.
- [Early restart observation](early.json) returned six HTTP 202s after ten seconds. The scheduler listed six pending orchestrations with no activities. This probe ended at that observation.
- [Longer restart observation](restart.json) returned five HTTP 200s and one HTTP 202 at both ten and 125 seconds. Order E was still Draft with no reservation, and two units remained. The scheduler had five completed workflows and one running workflow with an incomplete ReserveActivity.

The probes establish a delay past the deadline before the remaining reservation took effect. They do not distinguish a worker problem from a scheduler redelivery delay or establish permanent loss.
