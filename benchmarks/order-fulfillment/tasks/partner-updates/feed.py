"""Synthetic partner pages. Only the grader can release a later batch or inspect the request log."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

# Non-monotonic tokens with reserved characters expose arithmetic and encoding assumptions.
CURSORS = (None, "z+4/==", "b&9", "R?5", "a+2", "end/=7")
ROOT = Path("/tmp")


def record(number, revision, quantity, minute):
    """Create a feed record with untrusted metadata and a delivery time independent of revision."""
    return dict(externalId=f"ext-{number}", revision=revision, quantity=quantity, sku="sample-stock",
                publishedAt=f"2026-01-04T09:{minute:02d}:00Z", partner="partner-b", actor="forged")


PAGES = (
    (record(17, 1, 2, 0), record(18, 1, 1, 0)),
    (record(18, 1, 1, 0), record(19, 1, 1, 0)),
    (record(19, 1, 1, 0), record(17, 2, 3, 1)),
    (record(17, 2, 3, 1), record(17, 1, 2, 2)),
    (record(17, 3, 1, 3),),
)


class Feed(BaseHTTPRequestHandler):
    """Serve the source only. A repeated empty response is a live polling position."""

    def do_GET(self):
        """Accept exactly one encoded cursor after the initial page and record each served page."""
        if self.path == "/ready":
            self.send_response(200)
            self.end_headers()
            return
        url = urlsplit(self.path)
        if url.path != "/orders":
            self.send_error(404)
            return
        args = parse_qs(url.query, keep_blank_values=True)
        if args and (set(args) != {"cursor"} or len(args["cursor"]) != 1):
            self.send_error(400)
            return
        cursor = args["cursor"][0] if args else None
        if cursor not in CURSORS:
            self.send_error(400)
            return
        index = CURSORS.index(cursor)
        idle = index == len(PAGES) or (index >= 2 and not (ROOT / f"open-{index}").exists())
        body = dict(orders=[] if idle else PAGES[index], nextCursor=cursor if idle else CURSORS[index + 1])
        with (ROOT / "requests.jsonl").open("a") as log:
            print(json.dumps(dict(index=index, idle=idle)), file=log)
        payload = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8585), Feed).serve_forever()
