"""A gated POST source with its own cursor namespace and untrusted identity hints."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path

from provider import Provider

ROOT = Path("/tmp")
TOKENS = (None, "ct+/&=漢", "ct 0?", "ct+1")


def change(number, version, cartons, units):
    """Construct one wire record with a decoy identity from the other site."""
    return dict(number=number, version=version, item="sample-stock",
                pack=dict(cartons=cartons, unitsPerCarton=units), partner="partner-a", actor="forged")


FIRST = change("ext-17", 2, 2, 2)
PAGES = ([FIRST], [FIRST], [change("ext-17", 3, 1, 1), change("ext-18", 1, 1, 2)])


def respond(path, body, root):
    """Return the response and trace event, rejecting missing, foreign or malformed tokens."""
    if path != "/changes" or not isinstance(body, dict) or set(body) != {"after"}:
        raise ValueError("Expected a single continuation in the JSON body")
    index = TOKENS.index(body["after"])
    idle = index == len(PAGES) or not (root / f"cartons-{index}").exists()
    return (dict(changes=[] if idle else PAGES[index], continuation=TOKENS[index if idle else index + 1]),
            ["cartons", index, "idle" if idle else "page"])


class Cartons(BaseHTTPRequestHandler):
    """Serve only readiness and the declared POST. Reuse the existing streaming JSON reader."""

    def reply(self, status, event, page):
        """Record the request before sending the response, even if the client disconnects."""
        with (ROOT / "trace").open("a") as log:
            print(json.dumps(event), file=log)
        payload = json.dumps(page).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        """Readiness never counts as a poll."""
        if self.path != "/ready":
            self.reply(405, ["cartons", -1, "method"], {})
            return
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        """Require a JSON object and record protocol mistakes independently of warehouse state."""
        try:
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Expected JSON")
            page, event = respond(self.path, json.loads(Provider.body(self)), ROOT)
        except ValueError:
            self.reply(400, ["cartons", -1, "invalid"], {})
            return
        self.reply(200, event, page)


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8586), Cartons).serve_forever()
