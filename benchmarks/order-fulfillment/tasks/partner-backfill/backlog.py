"""Two independent streams. Only the grader can unblock archive responses and release live edits."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Lock
import time
from urllib.parse import parse_qs, urlsplit

ROOT = Path("/tmp")
LOCK = Lock()
TOKENS = {"live": (None, "live+/=2", "live&1"), "archive": (None, "old+3", "old/2=?", "old&1")}


def order(number, revision, quantity):
    """Return a partner payload with deliberately untrusted identity hints."""
    return dict(externalId=f"ext-{number}", revision=revision, sku="sample-stock", quantity=quantity,
                partner="partner-b", actor="forged", publishedAt=f"2026-01-04T09:0{revision}:00Z")


PAGES = {
    "live": [[order(17, 2, 3)], [order(17, 3, 1)]],
    "archive": [[order(18, 1, 1), order(19, 1, 1)], [order(17, 2, 3)], [order(20, 1, 1)]],
}


def record(stream, index, event):
    """Write one complete trace line even when another handler is finishing a page."""
    with LOCK, (ROOT / "trace").open("a") as log:
        print(json.dumps([stream, index, event]), file=log)


class Backlog(BaseHTTPRequestHandler):
    """Serve live polls concurrently with an outstanding archive request."""

    def do_GET(self):
        """Reject unknown cursors and withhold selected responses until the grader opens the gate."""
        url = urlsplit(self.path)
        if url.path == "/ready":
            self.send_response(200)
            self.end_headers()
            return
        stream = {"/orders": "live", "/history/orders": "archive"}.get(url.path)
        if stream is None:
            self.send_error(404)
            return
        args = parse_qs(url.query, keep_blank_values=True)
        if args and (set(args) != {"cursor"} or len(args["cursor"]) != 1):
            self.send_error(400)
            return
        cursor = args["cursor"][0] if args else None
        if cursor not in TOKENS[stream]:
            self.send_error(400)
            return
        index = TOKENS[stream].index(cursor)
        gate = ROOT / f"{stream}-{index}"
        if stream == "archive" and index in (1, 2):
            record(stream, index, "waiting")
            deadline = time.monotonic() + 75
            while not gate.exists():
                if time.monotonic() >= deadline:
                    record(stream, index, "timeout")
                    self.send_error(503)
                    return
                time.sleep(.03)
        idle = index == len(PAGES[stream]) or (stream == "live" and not gate.exists())
        rows = [] if idle else PAGES[stream][index]
        token = cursor if idle else TOKENS[stream][index + 1]
        payload = json.dumps(dict(orders=rows, nextCursor=token)).encode()
        record(stream, index, "idle" if idle else "page")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8585), Backlog).serve_forever()
