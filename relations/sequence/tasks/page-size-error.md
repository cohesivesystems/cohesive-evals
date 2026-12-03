# Identify invalid page size in the HTTP response

For an invalid `pageSize` on `GET /loads`, return HTTP 400 and a JSON body containing a `code` of `invalid-page-size`. Keep the existing `invalid-query` code for invalid offsets. If both parameters are invalid, report the invalid offset first. Valid requests must keep the same results and status.
