"""Record C4 attempts and simulate a receiver committing before its reply is lost."""

import json
import time
from pathlib import Path
from http.server import ThreadingHTTPServer
from receiver import Customer, LOCK

INBOX = {}
HOLD = Path("/tmp/hold")


class MoveCustomer(Customer):
    """Reuse W1 request decoding with independent inboxes per destination."""

    def receive(self, key, data, **evidence):
        """Pin the first body, recording every attempt including conflicting replays."""
        with LOCK:
            channel = (self.path, key)
            fresh = channel not in INBOX
            INBOX.setdefault(channel, data)
            held = HOLD.exists() and HOLD.read_text().strip() == self.path
            ack = not held and self.command == "POST"
            if ack:
                try:
                    self.send_response(204)
                    self.end_headers()
                    self.wfile.flush()
                except ConnectionError:
                    ack = False
            row = dict(path=self.path, method=self.command, key=key, body=data, fresh=fresh,
                       ack=ack, media=self.headers.get_content_type(), conflict=INBOX[channel] != data)
            with open("/tmp/trace", "a", encoding="utf8") as log:
                print(json.dumps(row), file=log)
            if not ack:
                self.close_connection = True

        if held:
            while HOLD.exists():
                time.sleep(.05)

    def unexpected(self):
        """Capture non-POST traffic, except for the local fixture readiness probe."""
        if self.path == "/ready" and self.command == "GET":
            return super().do_GET()
        self.receive(None, None)

    do_GET = do_DELETE = do_PUT = do_HEAD = do_PATCH = unexpected


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8587), MoveCustomer).serve_forever()
