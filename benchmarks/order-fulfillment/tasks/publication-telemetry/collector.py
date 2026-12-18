"""Loopback Elasticsearch gateway and telemetry sink with a private, timestamped attempt ledger."""
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time
from urllib.parse import unquote, urlsplit

LOCK = threading.Lock()
LOG = Path("/tmp/ledger")
FAIL = Path("/tmp/fault")


def log(**entry):
    """Append one completed observation as a single JSON line inside the evaluator container."""
    with LOCK, LOG.open("a") as stream:
        print(json.dumps(dict(entry, at=time.time_ns() // 1_000_000)), file=stream)


def fault(key):
    """Consume at most one failure for the specified location or export."""
    with LOCK:
        if FAIL.exists() and FAIL.read_text() == key:
            FAIL.unlink()
            return True
    return False


class Gateway(BaseHTTPRequestHandler):
    """Record exports separately from real single-document search requests."""

    def send(self, status, body=b"", headers=()):
        """Preserve product identification, encoding and HTTP status across the relay."""
        self.send_response(status)
        for name, value in headers:
            if name.lower() in {"content-type", "content-encoding", "x-elastic-product", "location"}:
                self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def handle_call(self):
        """Reject one selected write before forwarding and capture the actual upstream acknowledgement."""
        path = urlsplit(self.path).path
        if path == "/ready":
            return self.send(200)
        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            parts = []
            while size := int(self.rfile.readline().split(b";")[0], 16):
                parts.append(self.rfile.read(size))
                self.rfile.readline()
            self.rfile.readline()
            body = b"".join(parts)
        else:
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if path == "/telemetry":
            try:
                data = json.loads(body)
            except ValueError:
                data = None
            status = 503 if fault("export") else 204
            log(event="export", data=data, status=status)
            return self.send(status)
        writing = self.command in ("POST", "PUT") and "/_doc/" in path
        site = unquote(path.rsplit("/", 1)[-1])
        if writing and fault(site):
            time.sleep(.35)
            log(event="index", site=site, status=503)
            return self.send(503, b'{"error":{"type":"unavailable_shards_exception","reason":"retry"},"status":503}',
                             [("Content-Type", "application/json"), ("X-Elastic-Product", "Elasticsearch")])
        conn = http.client.HTTPConnection("127.0.0.1", 9200, timeout=8)
        try:
            headers = {k: v for k, v in self.headers.items()
                       if k.lower() in ("content-type", "content-encoding", "accept", "accept-encoding")}
            conn.request(self.command, self.path, body, headers)
            response = conn.getresponse()
            result = response.read()
            if writing:
                log(event="index", site=site, status=response.status)
            self.send(response.status, result, response.getheaders())
        finally:
            conn.close()

    do_GET = do_PUT = do_POST = do_HEAD = do_DELETE = handle_call


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 9393), Gateway).serve_forever()
