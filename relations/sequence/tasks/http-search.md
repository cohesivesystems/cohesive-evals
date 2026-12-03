# Expose region-filtered pages over HTTP

Expose `GET /loads` with optional `region`, `offset`, and `pageSize` query parameters. Apply the existing region filter before paging. Return the search results in their existing stable order. Default to offset `0` and page size `20`; accept nonnegative integer offsets and integer page sizes from `1` through `100`. Return an empty result page beyond the end. Reject invalid parameters with HTTP 400 and a JSON body containing a `code` of `invalid-query`. Preserve existing search and summary behavior.
