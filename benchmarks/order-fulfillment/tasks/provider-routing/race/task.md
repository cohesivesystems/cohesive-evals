# Keep cancellation and partner reservation mutually exclusive

A shopper can abandon a draft while the warehouse requests partner stock. Only
one request may win. The partner has no release operation. Refusing a cancellation
after admission is safer than leaving an external commitment on a cancelled order.

Use the existing order cancel and partner reservation routes. With a valid fresh
draft and valid inputs, honor the first durable decision, regardless of response
order. A timeout, network failure or pair of refusals cannot count as a winner.

* Cancellation wins. Return the usual 200 Cancelled order, including on retry.
  A reservation receives 409, has no status resource and never contacts a provider.
* Admission wins. Return empty 202. Cancellation returns 409 with code
  `OrderNotCancellable` even when the provider has yet to respond. The order remains
  Draft. Preserve the original provider and key across restart, retry and route change.
  A conflicting intent still receives 409. Confirmed as well as pending work blocks
  cancellation, including work accepted by the previous release.

Keep P1, including 400 for invalid input and 404 for missing orders, existing lifecycle
rules, stock, reviews and published pages. This step covers ordinary draft cancellation.
Returning unshipped units from a packed order is a separate operation. Start with
consistent history. Repairing contradictory decisions accepted by an older host and
operating mixed-version writers during upgrade are outside this step.
