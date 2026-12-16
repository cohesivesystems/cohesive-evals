"""Test broker-observation classification without relying on participant code."""
import json
import unittest
from unittest.mock import patch
from verify_broker import TOPIC, WrongObservation, committed_offset, event_value


class BrokerObservations(unittest.TestCase):
    """Pin the contract's event identity type and the consumer-group offset used for the replay fence."""

    def test_envelope(self):
        """Boolean, absent and malformed identities are product failures. A delete keeps its old image."""
        deleted = {"eventId": 1, "previousLine": {"id": "x"}, "currentLine": None, "locations": ["A"]}
        self.assertEqual(deleted, event_value({"value": json.dumps(deleted)}))
        for value in ("null", "{", "{}", json.dumps(dict(deleted, eventId=True))):
            with self.subTest(value=value), self.assertRaises(WrongObservation):
                event_value({"value": value})

    @patch("verify_broker.rpk")
    def test_commit_fence(self, rpk):
        """Read the specified partition's committed offset, including an uncommitted group."""
        rpk.return_value.returncode = 0
        header = "TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\n"
        rpk.return_value.stdout = header + f"{TOPIC} 0 12 16 4"
        self.assertEqual(12, committed_offset("node", "warehouse-search"))
        rpk.return_value.stdout = header + f"{TOPIC} 0 - 16 -"
        self.assertIsNone(committed_offset("node", "warehouse-search"))
