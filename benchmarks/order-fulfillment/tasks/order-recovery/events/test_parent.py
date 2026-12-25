"""Regression checks for the two qualified PostgreSQL recovery harnesses."""

import json
import unittest

from qualify_events import HERE, h1, verify_recovery


class ParentTests(unittest.TestCase):
    """Keep both verified generations usable, with no substitutions between them."""

    def test_provenance(self):
        """Accept both real source sets but reject mixed runners and changed outcomes."""
        for store in ("conventional", "postgres"):
            with self.subTest(store=store):
                pin = json.loads((HERE.parent / f"{store}-results.json").read_text())
                current = dict(pin, runner=h1.sha(HERE.parent / "qualify_recovery.py"),
                               fixture=h1.sha(HERE.parent / "postgres_fixture.py"),
                               reference={name: h1.sha(HERE.parent / "postgres" / name)
                                          for name in pin["reference"]})
                self.assertEqual(verify_recovery(pin), store)
                self.assertEqual(verify_recovery(current), store)
                for field in ("runner", "fixture", "reference"):
                    with self.assertRaisesRegex(ValueError, "H2 harness"):
                        verify_recovery({**current, field: pin[field]})
                with self.assertRaisesRegex(ValueError, "results"):
                    verify_recovery(dict(current, results={}))


if __name__ == "__main__":
    unittest.main()
