"""Exercise provider identity, causality and independently armed outage behavior offline."""
from pathlib import Path
import sqlite3
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.extend([str(ROOT / "driver"), str(ROOT / "payment"), str(ROOT / "partner-reservation")])
from processor import SCHEMA, authorize
from audit import REPEAT, RUN, check_tool_change, check_upgrade, verify_decisions
from cohesive_evals.evidence import read_json
from settlement_processor import MOVES, record_attempt, transfer


class ProcessorTests(unittest.TestCase):
    """Pin which provider effects are deduplicated, and which errors the app must prevent."""

    def setUp(self):
        """Create the inherited decision without any money movement."""
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA + MOVES)
        _, self.approval, _ = authorize(self.db, "a", "order", 1200, "USD")

    def test_attempts_count_duplicates_independently_of_movements(self):
        """A blocked retry and a deduplicated POST both count without creating money movements."""
        for armed in ("captures", "captures", None):
            record_attempt(self.db, "POST", "captures")
            transfer(self.db, "captures", "same", self.approval, armed)
        self.assertEqual([("POST", "captures")] * 3, self.db.execute("SELECT * FROM attempts").fetchall())
        self.assertEqual((1,), self.db.execute("SELECT count(*) FROM movements").fetchone())

    def test_two_ambiguous_commits(self):
        """Block replay after each commit, then recover the exact receipt using the old key."""
        source = self.approval
        for kind in ("captures", "refunds"):
            code, reference, dropped = transfer(self.db, kind, "one", source, kind)
            self.assertEqual((201, True), (code, dropped))
            self.assertEqual((503, None, False), transfer(self.db, kind, "one", source, kind))
            self.assertEqual((200, reference, False), transfer(self.db, kind, "one", source))
            self.assertEqual((409, None, False), transfer(self.db, kind, "one", "different"))
            source = reference
        self.assertEqual(2, self.db.execute("SELECT count(*) FROM movements").fetchone()[0])

    def test_refunds_require_capture_and_changed_keys_duplicate_effects(self):
        """Reject unrelated sources, while keeping an unsafe retry visible to the grader."""
        self.assertEqual(404, transfer(self.db, "refunds", "one", self.approval)[0])
        self.assertEqual(404, transfer(self.db, "captures", "one", "unknown")[0])
        first = transfer(self.db, "captures", "one", self.approval)
        duplicate = transfer(self.db, "captures", "two", self.approval)
        self.assertEqual((201, 201), (first[0], duplicate[0]))
        self.assertNotEqual(first[1], duplicate[1])

    def test_handoff_rejects_wrong_order_or_receipt(self):
        """Require both handed-off decisions to match their corresponding reservation orders."""
        seed = dict(reservedOrderId="a", declinedOrderId="b")
        decisions = [["x", "a", 1200, "USD", "approved", 0], ["y", "b", 50001, "USD", None, 1]]
        inventory = [["r", "a", "partner-widget", 2, "receipt"], ["s", "b", "partner-widget", 1, "other"]]
        verify_decisions(seed, decisions, inventory)
        with self.assertRaises(ValueError):
            verify_decisions(seed, decisions[::-1], inventory)
        with self.assertRaises(ValueError):
            verify_decisions(seed, decisions, inventory[::-1])
        decisions[1][4] = "spurious"
        with self.assertRaises(ValueError):
            verify_decisions(seed, decisions, inventory)


class DeliveryRepeatTests(unittest.TestCase):
    """Reject task leaks and dependency substitutions in the repeat's starter files."""

    def test_missing_refund_requires_a_confirmed_capture(self):
        """A setup failure, an earlier stall or even one processor refund call spoils the control."""
        from discovery_pair import check_control
        result = dict(kind="behavioral", assertion="commit-refunds")
        counts = {"POST captures": 1, "GET refunds": 0, "POST refunds": 0}
        attempts = dict(committed=1, total=counts)
        self.assertEqual("commit-refunds", check_control(result, attempts))
        for grade, calls in [(dict(kind="setup"), attempts), (dict(result, assertion="commit-captures"), attempts),
                             (result, dict(attempts, committed=0)),
                             (result, dict(attempts, total={**counts, "POST refunds": 1}))]:
            with self.subTest(grade=grade, calls=calls), self.assertRaises(ValueError):
                check_control(grade, calls)

    def test_mixed_fields_require_a_specific_denial_without_processor_traffic(self):
        """Exclude unrelated host failures, redacted ledgers and denials after payment work."""
        from discovery_pair import check_ownership_denial

        result = dict(kind="behavioral", assertion="refund-before-capture", expected=409, observed=403)
        counts = {"GET captures": 0, "POST captures": 0, "GET refunds": 0, "POST refunds": 0}
        calls = dict(committed=0, total=counts)
        check_ownership_denial(result, calls)
        for grade, attempts in [
            (dict(result, kind="setup"), calls),
            (dict(result, observed=500), calls),
            (dict(result, assertion="capture"), calls),
            (result, dict(calls, committed=1)),
            (result, dict(calls, total={})),
            (result, dict(calls, total={**counts, "GET captures": 1})),
        ]:
            with self.subTest(grade=grade, attempts=attempts), self.assertRaises(ValueError):
                check_ownership_denial(grade, attempts)

    def test_restricted_identity_removes_only_the_other_grant(self):
        """Reject drift in the demo fixture before running a grant control on a copied host."""
        from tempfile import TemporaryDirectory
        from discovery_pair import restricted_identity

        with TemporaryDirectory() as folder:
            root = Path(folder)
            fixture = Path("src/Fulfillment.Application/FulfillmentDemoIdentity.cs")
            source = root / "source"
            demo = source / fixture
            demo.parent.mkdir(parents=True)
            original = 'grants = ["fulfillment.write", "fulfillment.read"]'
            demo.write_text(original)
            for grant in ("read", "write"):
                restricted_identity(source, root / grant, grant)
                self.assertEqual(f'grants = ["fulfillment.{grant}"]', (root / grant / fixture).read_text())
                self.assertEqual(original, demo.read_text())
            demo.write_text(original * 2)
            with self.assertRaises(ValueError):
                restricted_identity(source, root / "unexpected", "read")
            self.assertFalse((root / "unexpected").exists())

    def test_growth_keeps_concurrent_actions_together(self):
        """Repeated lookups share a bucket. Shell plus MCP results stay unattributed."""
        from discovery_pair import input_growth
        lookup = dict(type="mcpToolCall", tool="lookup")
        shell = dict(type="commandExecution")
        rows = [dict(actions=[lookup, lookup], inputGrowth=2),
                dict(actions=[shell, lookup], inputGrowth=5),
                dict(actions=[lookup], inputGrowth=-3),
                dict(actions=[], inputGrowth=1)]
        self.assertEqual(dict(lookup=2, mixed=5, noAction=1), input_growth(rows))

    def test_capability_list_is_the_only_guide_edit(self):
        """Reject a targeted instruction or reordered topics, even if the example still builds."""
        from discovery_pair import index_excerpt, with_capabilities
        old = "# Offline checks with Cohesive\nExample"
        indexed = with_capabilities(old, "a first\nb second")
        self.assertEqual("- a first\n- b second", index_excerpt(indexed, old))
        for invalid in (old, "Use b.\n" + indexed, indexed.replace("- a ", "- z ")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                index_excerpt(invalid, old)

    def test_cli_arms_share_the_same_parent_and_task(self):
        """Only the MCP refresh instructions and condition name may differ in the packet."""
        from discovery_pair import PARENT, dispatch_for
        parent = read_json(REPEAT / PARENT / "dispatch.json")
        code = dispatch_for("cohesive", parent["source"], "shared")
        mcp = dispatch_for(PARENT, parent["source"], "shared")
        self.assertEqual(parent["packet"], mcp["packet"])
        self.assertEqual(mcp["packet"], code["packet"] + "\nSemantic MCP tools inspect" +
                         parent["packet"].split("\nSemantic MCP tools inspect")[1])
        self.assertEqual(mcp, dict(code, packet=mcp["packet"], arm=PARENT))

    def test_discovery_repeat_changes_only_the_server(self):
        """Changing the task, permissions or tool inventory would spoil the comparison."""
        pins = read_json(REPEAT / "cohesive-mcp/pins.json")
        updated = dict(pins, serverDll="new-dll", serverTreeSha256="new-tree")
        check_tool_change(pins, updated)
        for key in ("dispatchSha256", "execServer", "containerOptions", "tools"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "MCP server"):
                check_tool_change(pins, {**updated, key: "changed"})
        with self.assertRaisesRegex(ValueError, "MCP server"):
            check_tool_change(pins, pins)

    def test_integrated_discovery_rejects_mixed_releases(self):
        """Reject a different release, manifest or extracted CLI before authoring or audit."""
        from unittest.mock import patch
        from discovery_pair import INTEGRATED_RELEASES, tool_pins

        for pair in INTEGRATED_RELEASES:
            tools = tool_pins(pair)
            for key in ("tag", "manifest", "cliTree"):
                def substitute(path):
                    """Change one tool pin while keeping the application and environment fixed."""
                    if path == pair / "tools.json":
                        return {**tools, key: "stale"}
                    return read_json(path)

                with self.subTest(pair=pair.name, key=key), patch("discovery_pair.read_json", substitute):
                    with self.assertRaises(ValueError):
                        tool_pins(pair)

    def test_atomic_example_changes_both_tools_and_preserves_the_lookup_manifest(self):
        """Prevent mixing a new catalog with stale binaries or application references."""
        from unittest.mock import patch
        from discovery_pair import DISCOVERY_ONLY, tool_pins

        for pair, parent in DISCOVERY_ONLY.items():
            original = tool_pins(parent)
            current = tool_pins(pair)
            wrong = {key: original[key] for key in ("cliTree", "serverTree", "serverDll")}
            wrong["lookupManifest"] = current["manifest"]
            for key, stale in wrong.items():
                def substitute(path):
                    """Replace one discovery pin while preserving the previous trial."""
                    if path == pair / "tools.json":
                        return {**current, key: stale}
                    return read_json(path)

                with self.subTest(pair=pair.name, key=key), patch("discovery_pair.read_json", substitute):
                    with self.assertRaises(ValueError):
                        tool_pins(pair)

    def test_receipt_repeat_keeps_the_guide_and_external_dependencies(self):
        """Reject helpful hints, unrelated package changes and a substituted SDK package."""
        from discovery_pair import GUIDE, PARENT, RECEIPT_PARENTS, receipt_source

        for pair, parent in RECEIPT_PARENTS.items():
            previous = read_json(parent / PARENT / "dispatch.json")["source"]
            updated = read_json(pair / PARENT / "dispatch.json")["source"]
            receipt_source(previous, updated, pair=pair)
            external = next(path for path in updated if path.startswith("packages/Npgsql."))
            sdk = next(path for path in updated if path.startswith("packages/Cohesive.Integrations."))
            for path in (GUIDE.name, external, sdk, "extra-example.md"):
                with self.subTest(pair=pair.name, path=path), self.assertRaisesRegex(ValueError, "Unexpected SDK"):
                    receipt_source(previous, {**updated, path: "edited"}, pair=pair)

    def test_bound_authorization_rejects_a_submission_before_restore(self):
        """A frozen author's settlement implementation must never enter the new starter."""
        from tempfile import TemporaryDirectory
        from discovery_pair import bound_authorization

        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "PaymentSettlementStore.cs").touch()
            with self.assertRaisesRegex(ValueError, "unedited settlement-11"):
                bound_authorization(root, root / "feed", root / "out")
            self.assertFalse((root / "out").exists())

    def test_authorization_upgrade_requires_both_decisions_after_restart(self):
        """A passed label cannot hide a missing conflict check or a changed provider workload."""
        from tempfile import TemporaryDirectory
        from shutil import copytree
        from discovery_pair import AUTHORIZATION, audit_authorization, dump

        for name, metric in (("upgrade", "conflicts"), ("wire", "declined")):
            with self.subTest(name=name), TemporaryDirectory() as directory:
                starter = copytree(AUTHORIZATION / "starter", Path(directory) / "starter")
                audit_authorization(starter)
                path = starter / f"{name}.json"
                dump(path, {**read_json(path), metric: 0})
                with self.assertRaisesRegex(ValueError, "payment checkpoint"):
                    audit_authorization(starter)

    def test_authorization_checkpoint_only_changes_the_pinned_source(self):
        """Reject a restored store or extra edits, even with the correct guide and tools."""
        from discovery_pair import AUTHORIZATION, CONTEXT, PARENT, receipt_source, tool_pins

        prior = read_json(CONTEXT / PARENT / "dispatch.json")["source"]
        updated = read_json(AUTHORIZATION / PARENT / "dispatch.json")["source"]
        self.assertEqual(tool_pins(CONTEXT), tool_pins(AUTHORIZATION))
        store = "src/Fulfillment.Application/PaymentAuthorizationStore.cs"
        self.assertNotIn(store, updated)
        for path in (store, "src/Fulfillment.Application/PaymentStorage.cs", "tests/verify-payment-authorization.py"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Unexpected SDK"):
                receipt_source(prior, {**updated, path: prior[store] if path == store else "edited"}, pair=AUTHORIZATION)

    def test_conventional_must_match_exactly(self):
        """Even project changes are out of scope for the conventional starter."""
        path = "src/Fulfillment.Application/Fulfillment.Application.csproj"
        with self.assertRaisesRegex(ValueError, "Conventional starter"):
            check_upgrade("conventional", {path: "old"}, {path: "new"})

    def test_only_the_published_sdk_may_replace_packages(self):
        """Hold the original application and all external package hashes fixed."""
        for arm in ("cohesive", "cohesive-mcp"):
            source = read_json(RUN / arm / "input/checkpoint.json")["source"]
            upgraded = read_json(REPEAT / arm / "dispatch.json")["source"]
            check_upgrade(arm, source, upgraded)
            sdk = next(path for path in upgraded if path.startswith("packages/Cohesive."))
            other = next(path for path in upgraded if path.startswith("packages/Npgsql."))
            for path in (sdk, other, "src/Fulfillment.Application/Program.cs", "hint.md"):
                with self.subTest(arm=arm, path=path):
                    with self.assertRaisesRegex(ValueError, "Unexpected SDK"):
                        check_upgrade(arm, source, {**upgraded, path: "different"})


class ReceiptControlTests(unittest.TestCase):
    """Require positive evidence of receipt rejection after an upgrade."""

    def setUp(self):
        """Model a committed refund, a subsequent lookup and a parked matching key."""
        self.result = dict(kind="behavioral", assertion="refund-restored", observed=[
            200, dict(state="RefundPending", captureReference="cap", refundReference=None)])
        before = {"POST captures": 1, "POST refunds": 1, "GET refunds": 1}
        self.calls = dict(beforeUpgrade=before, total={**before, "GET refunds": 2}, committed=2,
                          delivery=dict(Attempts=1, Parked=True, Eligible=True, HasPinnedKey=True, KeyMatches=True))

    def test_only_matching_parked_receipt_counts(self):
        """Rule out idle workers, wrong-key parking and setup failures."""
        from discovery_pair import require_wrong_source

        require_wrong_source(self.result, self.calls)
        for field in self.calls["delivery"]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                changed = {**self.calls["delivery"], field: False}
                require_wrong_source(self.result, dict(self.calls, delivery=changed))
        with self.assertRaises(ValueError):
            require_wrong_source(dict(kind="infrastructure"), self.calls)

    def test_recovery_requires_lookup_without_a_duplicate_post(self):
        """A deduplicated second POST or a lookup made before replacement is insufficient."""
        from discovery_pair import require_wrong_source

        for field, value in (("POST refunds", 2), ("GET refunds", 1)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                total = {**self.calls["total"], field: value}
                require_wrong_source(self.result, dict(self.calls, total=total))
        with self.assertRaises(ValueError):
            require_wrong_source(self.result, dict(self.calls, committed=3))

    def test_creation_replay_rejects_a_different_submission_before_relocking(self):
        """The creation patch applies only to the frozen settlement-06 MCP tree."""
        from tempfile import TemporaryDirectory
        from discovery_pair import CREATION, PARENT, build_receipt_replay

        with TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaisesRegex(ValueError, "frozen submission"):
                build_receipt_replay(PARENT, root, root / "feed", root / "work", artifacts=CREATION)
            self.assertFalse((root / "work").exists())

    def test_capture_upgrade_requires_a_new_capture_lookup(self):
        """A refund lookup or a lookup before the crash cannot recover a lost capture reply."""
        from discovery_pair import check_movements

        before = {"POST captures": 1, "GET captures": 1, "POST refunds": 0, "GET refunds": 0}
        total = {"POST captures": 1, "GET captures": 2, "POST refunds": 1, "GET refunds": 1}
        calls = dict(committed=2, beforeUpgrade=before, total=total)
        check_movements(calls, 1, 1, "capture")
        for field, value in (("GET captures", 1), ("POST captures", 2)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                check_movements(dict(calls, total={**total, field: value}), 1, 1, "capture")
        with self.assertRaises(ValueError):
            check_movements(calls, 1, 1, "refund")
