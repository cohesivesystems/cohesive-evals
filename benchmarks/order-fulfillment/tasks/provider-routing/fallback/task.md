# P4 · Keep reserving safely when a provider stops accepting work

When the chosen warehouse partner refuses new work, try the next eligible
account without asking the customer to resubmit. A temporary outage can hide
a successful reservation. Never hold the same stock twice.

Freeze the eligible accounts from [P3](../capabilities/task.md) when accepting
the intent, preferred eligible account first, then the remaining eligible
accounts in warehouse order. Deduplicate accounts. Preserve the original
key and payload across this list. Old single-account reservations stay
single-account. No new public request fields.

A provider may now durably refuse a key. Both reservation submission and
lookup then return 422 with JSON fields `code` equal to `NotAccepted` and
`key` equal to the exact submitted key. This is an irreversible promise
for that account that the key has never committed and can never commit.
Only this proof permits contacting the next account, including a lookup.
A miss permits submitting to the same account. A timeout, disconnect,
503, conflict, invalid receipt or unrecognized refusal leaves the outcome
unknown. Reconcile at that account by key. Never advance on retry count.

Keep the existing 202, replay, conflict and status contract. While uncertain
stay Pending. After all eligible accounts definitively refuse, expose
`{"state":"Declined","reference":null,"revision":1}` on the reservation GET.
The accepted intent remains immutable. Cancelling a declined draft completes
normally (200) without external release. A reservation accepted by an
alternate is an ordinary reservation. Retain the winning account with the
receipt and return stock there even if the earlier provider is offline.
Preserve the [cancellation rules](../compensation/task.md) while work is
outstanding. Resolve within five seconds once the needed evidence and
services are available, including after worker replacement. Preserve the
paired historical stores and unrelated warehouse data.
