"""Customer simulator retaining a deduplicated inbox independently of the sender."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Lock
import time

LOCK = Lock()
ACK = Path("/tmp/ack")
LOG = Path("/tmp/log")
SELECTOR = Path("/tmp/hold.json")
INBOX = {}


class Customer(BaseHTTPRequestHandler):
    """Record all attempts, including invalid deliveries and replies lost after commit."""

    def do_GET(self):
        """Support fixture readiness without logging a shipment."""
        self.send_response(200 if self.path == "/ready" else 404)
        self.end_headers()

    def do_POST(self):
        """Commit once per key and drop any reply that was held when the request arrived."""
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        except ValueError:
            data = None
        key = self.headers.get("Idempotency-Key")
        self.receive(key, data)

    def receive(self, key, data, **evidence):
        """Record a validated delivery and any receiver observations before replying."""
        with LOCK:
            # W5 delays only matching facts. A successor would receive a real 204
            # if the sender attempted it early, making overtaking observable.
            ready = ACK.exists()
            if not ready and SELECTOR.exists() and isinstance(data, dict):
                match = json.loads(SELECTOR.read_bytes())
                ready = any(data.get(field) != value for field, value in match.items())
            fresh = key not in INBOX
            INBOX.setdefault(key, data)
            # Serialize the reply and log together so a subsequent request cannot
            # enter the ledger between accepting the fact and writing the 204.
            if ready:
                try:
                    self.send_response(204)
                    self.end_headers()
                    self.wfile.flush()
                except ConnectionError:
                    ready = False
            with LOG.open("a") as stream:
                print(json.dumps(dict(path=self.path, key=key, body=data, fresh=fresh, ack=ready, **evidence)), file=stream)
        if not ready:
            while not ACK.exists():
                time.sleep(.05)
            self.close_connection = True


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8184), Customer).serve_forever()
