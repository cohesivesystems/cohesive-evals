# Trace a correction through warehouse publication

After the fractional rollout, operators see a stale pick list. They need to distinguish database-to-search lag from search retries and see which source edit produced a replacement.

Instrument committed v2 picking line and stock PUTs and direct whole-unit scanner UPDATEs of those rows. An instrumented PUT carries traceparent and X-Source-Version headers. A scanner supplies the same strings with SET LOCAL warehouse.traceparent and SET LOCAL warehouse.source_version in its SQL transaction. A version is an opaque string. A valid W3C version 00 traceparent ends in 01 for sampled or 00 for unsampled. Both fields are supplied together. Ordinary writes without context still work and emit nothing. Ignore rolled-back and rejected writes. Do not mix concurrent locations. Each instrumented correction changes one visible page. The next instrumented edit at that site follows delivery of the previous one.

Use WAREHOUSE_SEARCH_URL when set for all page replacements (otherwise the existing Elasticsearch address). The evaluation gateway forwards ordinary Elasticsearch single-document requests and may return HTTP 503 before forwarding a replacement. Keep retrying transient failures. Measure from handling the source mutation through successful indexing, including failed attempts and backoff. Count failed search write requests for that replacement. Emit only after successful indexing.

When WAREHOUSE_TELEMETRY_URL is set, POST one JSON object per instrumented correction to that URL. Example for a sampled correction:

```json
{"labels":{"writer":"api","kind":"line"},"lagMs":432,"retries":1,"trace":{"traceparent":"00-0123456789abcdef0123456789abcdef-0123456789abcdef-01","location":"W8","version":"edit-92"}}
```

Use exactly those fields. Labels are limited to writer (api or scanner) and kind (line or stock). Lag is finite nonnegative milliseconds and retries is a nonnegative integer. Echo the original traceparent, location and version in the trace only. Omit the trace field entirely when unsampled. The collector accepts with 204 and may first return 503. Retry the exact record without repeating the search write or changing the metric. No collector is required when the URL is unset. Endpoints are supplied during evaluation only. You can use local doubles in tests.

Keep the existing exact quantity, scanner, active publication and page contracts. No full rebuild. Restore normal changes within two seconds and changes with transient failures within five seconds. Deliver telemetry within five seconds of publication. Keep the 48,000 PostgreSQL scan-entry allowance over a cold startup and five sparse edits. Include tests. Provide a repeatable --migrate invocation on the compiled application, even if a no-op.
