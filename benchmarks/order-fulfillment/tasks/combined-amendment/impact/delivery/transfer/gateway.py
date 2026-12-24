"""Independent reservation gateway with retained dispositions and commit-before-reply faults."""

import json
from http.server import ThreadingHTTPServer
from pathlib import Path
from secrets import token_hex
import time
from urllib.parse import unquote

from provider import Provider
from receiver import Customer, LOCK

BOOK = {}
STOCK = {}
CONFIG = Path("/tmp/config")
HOLD = Path("/tmp/hold")


def record(**row):
    """Write an observation under the caller's lock before acknowledging the request."""
    with open("/tmp/trace", "a", encoding="utf8") as log:
        print(json.dumps(row), file=log)


def commit(operation, body):
    """Apply one keyed effect, rejecting release without the actual replacement receipt."""
    mode = CONFIG.read_text().strip() if CONFIG.exists() else "normal"
    order = body["orderId"]
    state = STOCK.setdefault(order, {body["from"]: "original"})
    if operation == "reserve":
        if mode == "decline":
            return "Refused"
        if body["to"] in state or body["from"] not in state or body["reference"]:
            return None
        ticket = "ticket-" + token_hex(12)
        state[body["to"]] = ticket
        return ticket
    if state.get(body["to"]) != body["reference"] or body["from"] not in state:
        return None
    if operation == "release":
        if mode == "compensate":
            return "Refused"
        del state[body["from"]]
        return "Released"
    if operation == "undo":
        del state[body["to"]]
        return "Undone"
    return None


class Gateway(Customer):
    """Use the existing HTTP request decoder and expose no ledger mutation endpoint."""

    def reply(self, receipt):
        """Send the original terminal provider response."""
        data = json.dumps(dict(reference=receipt)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        """Resolve an exact idempotency key, or serve the fixture readiness check."""
        if self.path == "/ready":
            return super().do_GET()
        key = unquote(self.path.removeprefix("/receipts/"))
        with LOCK:
            item = BOOK.get(key) if self.path.startswith("/receipts/") else None
            record(action="lookup", key=key, found=item is not None)
        if item and HOLD.exists() and HOLD.read_text().strip() == item[0]:
            self.send_error(503)
        elif item:
            self.reply(item[2])
        else:
            self.send_error(404)

    def do_POST(self):
        """Accept buffered or chunked request bodies through the shared provider decoder."""
        try:
            data = json.loads(Provider.body(self))
        except ValueError:
            data = None
        self.receive(self.headers.get("Idempotency-Key"), data)

    def receive(self, key, data, **evidence):
        """Pin the exact intent, apply it once and optionally block its reply and lookups."""
        action = self.path.removeprefix("/")
        with LOCK:
            fresh = key not in BOOK
            try:
                if fresh:
                    receipt = commit(action, data) if key else None
                    if receipt:
                        BOOK[key] = (action, data, receipt)
                else:
                    verb, prior, value = BOOK[key]
                    receipt = value if (action, data) == (verb, prior) else None
            except (KeyError, TypeError):
                receipt = None
            held = HOLD.exists() and HOLD.read_text().strip() == action
            record(action=action, key=key, body=data, fresh=fresh, receipt=receipt,
                   stock=STOCK, held=held)
        if held:
            while HOLD.exists():
                time.sleep(.04)
            self.close_connection = True
        elif receipt:
            self.reply(receipt)
        else:
            self.send_error(409)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8588), Gateway).serve_forever()
