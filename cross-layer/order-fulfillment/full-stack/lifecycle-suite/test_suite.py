"""Exercise false assertions, type confusion and suite budget enforcement without candidate code."""
import unittest
from grade_suite import unpack


class SuiteTests(unittest.TestCase):
    """Reject invalid tests before measuring whether they can kill any mutation."""

    def setUp(self):
        """Provide one ordinary accepted partial-release expectation."""
        self.row=dict(command="release-quantity:1",accepted=True,status="Packed",held=True,remaining=3,released=1)

    def test_matched_oracle(self):
        """A valid authored step survives as an executable command and expected decision."""
        self.assertEqual(unpack([dict(name="release",steps=[self.row])])[0][1],["release-quantity:1"])

    def test_false_expected_state_and_numeric_bool(self):
        """Python equality alone must not admit a boolean where the public contract requires an integer."""
        for changed in (dict(released=True),dict(status="Shipped")):
            with self.subTest(changed=changed),self.assertRaises(ValueError):
                unpack([dict(name="bad",steps=[self.row|changed])])

    def test_repeated_name_and_step_budget(self):
        """Each case fits the declared limit and retained witnesses have unambiguous names."""
        case=dict(name="same",steps=[self.row])
        for suite in ([case,case],[dict(name="long",steps=[self.row]*5)]):
            with self.assertRaises(ValueError):
                unpack(suite)
