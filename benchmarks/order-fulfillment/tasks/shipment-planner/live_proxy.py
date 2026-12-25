"""Forward smoke-test chat completions unchanged to the pinned local model and retain each exchange."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen


class Recorder(BaseHTTPRequestHandler):
    """Record actual request/reply bodies without modifying model parameters or generated text."""

    def do_POST(self):
        """Relay one bounded model call, preserving HTTP status, content type and complete JSON."""
        body = self.rfile.read(int(self.headers["Content-Length"]))
        request = Request("http://127.0.0.1:11434" + self.path, data=body,
                          headers={"Content-Type": "application/json"})
        try:
            response = urlopen(request, timeout=100)
        except HTTPError as error:
            response = error
        with response:
            reply = response.read()
            with open("/tmp/live.jsonl", "a") as log:
                log.write(json.dumps(dict(request=json.loads(body), status=response.status,
                                          response=json.loads(reply))) + "\n")
            self.send_response(response.status)
            self.send_header("Content-Type", response.headers.get_content_type())
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8484), Recorder).serve_forever()
