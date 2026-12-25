"""Record attempted provider and webhook calls, including requests that receive an error."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json


class Witness(BaseHTTPRequestHandler):
    """Offer readiness for the fixture harness and reject all other requests after logging."""

    def record(self):
        """Persist each method and path before replying, even if the caller disconnects."""
        if self.command == "GET" and self.path == "/ready":
            status = 200
        else:
            with open("/tmp/trace", "a", encoding="utf-8") as stream:
                print(json.dumps([self.command, self.path]), file=stream)
            status = 503
        self.send_response(status)
        self.end_headers()

    do_GET = do_HEAD = do_PATCH = do_DELETE = do_PUT = do_POST = record


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8587), Witness).serve_forever()
