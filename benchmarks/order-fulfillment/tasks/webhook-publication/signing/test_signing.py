"""Probe the W3 receiver with synthetic requests outside the three references."""

import base64
import hashlib
import hmac
import unittest

from qualify_signing import WrongObservation, audit
from signed import verify_bytes


class SignatureTests(unittest.TestCase):
    """Check receiver isolation, duplicate headers and retry invariants."""

    def test_credentials_and_wire_bytes(self):
        """Even semantically equivalent JSON must verify against its actual byte representation."""
        key = bytes(range(32))
        raw = b'{"eventId":"one"}'
        current = dict(keyId="same", secret=base64.b64encode(key).decode())
        peer = dict(keyId="same", secret=base64.b64encode(key[::-1]).decode())
        tag = "v1=" + hmac.new(key, raw, hashlib.sha256).hexdigest()
        self.assertIsNone(verify_bytes(current, ["same"], [tag], raw))
        for config, labels, tags, payload in [
            (current, ["same"], [tag], raw + b" "),
            (current, ["same"], [tag], raw.replace(b"one", b"two")),
            (peer, ["same"], [tag], raw),
            (current, ["retired"], [tag], raw),
            (current, [], [tag], raw),
            (current, ["same"], [], raw),
            (current, ["same", "same"], [tag], raw),
            (current, ["same"], [tag, tag], raw),
        ]:
            with self.subTest(labels=labels, payload=payload):
                self.assertIsNotNone(verify_bytes(config, labels, tags, payload))

    def test_rotation(self):
        """Reject a stale label, missing replay or signed rewrite after the crash."""
        before = dict(label="initial", key="s", digest="one", ack=False)
        after = dict(before, label="new", ack=True)
        self.assertEqual(audit([before, after], "a"), 1)
        for rows in [[before], [before, dict(after, digest="two")], [before, dict(after, label="initial")]]:
            with self.assertRaises(WrongObservation):
                audit(rows, "a")


if __name__ == "__main__":
    unittest.main()
