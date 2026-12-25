"""Customer-side raw HTTP verifier for the independent W3 fixture."""

import base64
from hashlib import sha256
import hmac
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from receiver import Customer, LOCK, LOG


def verify_bytes(credential, labels, signatures, raw):
    """Return the rejection reason, or None for a single valid tag over the received bytes."""
    if labels != [credential["keyId"]]:
        return "key-id"
    if len(signatures) != 1 or not signatures[0].isascii():
        return "signature-header"
    secret = base64.b64decode(credential["secret"], validate=True)
    expected = "v1=" + hmac.digest(secret, raw, "sha256").hex()
    if not hmac.compare_digest(expected, signatures[0]):
        return "signature"
    return None


class SignedCustomer(Customer):
    """Keep receiver credentials independent and deny unauthenticated inbox writes."""

    def do_POST(self):
        """Check the original wire bytes before parsing, including on duplicate deliveries."""
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        credential = json.loads(Path("/tmp/active.json").read_bytes())
        reason = verify_bytes(credential, self.headers.get_all("X-Webhook-Key-Id", []),
                              self.headers.get_all("X-Webhook-Signature", []), raw)
        if reason:
            with LOCK, LOG.open("a") as stream:
                print(json.dumps(dict(invalid=reason)), file=stream)
            self.send_error(401)
            return
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        self.receive(self.headers.get("Idempotency-Key"), data, label=credential["keyId"],
                     digest=sha256(raw).hexdigest())


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8184), SignedCustomer).serve_forever()
