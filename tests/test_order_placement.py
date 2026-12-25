"""Exercise archived order placement results and reject damaged samples offline."""

import shutil
import unittest
from collections import Counter
from itertools import pairwise
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from cohesive_evals import (
    order_allocations,
    order_batching,
    order_budgets,
    order_completion,
    order_contention,
    order_fairness,
    order_handoff,
    order_insert_dispatch,
    order_inserts,
    order_isolation,
    order_multi,
    order_placement,
    order_pool,
    order_races,
    order_read_write,
    order_recovery,
    order_recovery_parallel,
    order_recovery_serial,
    order_recovery_storage,
    order_recovery_takeover,
    order_reduction,
    order_saturation,
    order_tail,
    order_width,
    order_write_plans,
    order_write_response,
)
from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details.load import read_trials

PROBE = (
    Path(__file__).resolve().parents[1]
    / "benchmarks/order-fulfillment/probes/order-placement"
)
NATIVE = PROBE / "native"


class PlacementTests(unittest.TestCase):
    """Check the archived experiment and the assumptions used in paired summaries."""

    def check_recovery_mutations(self, trial, study, mutations):
        """Reject each corrupted observation independently and restore the archived value."""
        for obj, key, value, reason in mutations:
            with self.subTest(field=key, value=value):
                original = obj[key]
                obj[key] = value
                try:
                    with self.assertRaisesRegex(ValueError, reason):
                        order_recovery_takeover.checked_trial(trial, 0, study)
                finally:
                    obj[key] = original

    def test_order_recovery_host(self):
        """Verify both host crash cuts, stale release and repair after a second rollback."""
        study = order_recovery_takeover.HOST_RECOVERY
        probe = PROBE.parent / "order-recovery"
        report = order_recovery_takeover.replay(probe, study)
        clusters = set()
        for name, trial in read_trials(probe / study.directory).items():
            clusters.add(trial["cases"][0]["before"]["cluster"])
            timelines = []
            for row in trial["cases"]:
                timelines.append(row["lag"]["timeline"])
                if row["secondLag"]:
                    timelines.append(row["secondLag"]["timeline"])
                self.assertFalse(row["denied"]["messages"][0]["allowed"])
                self.assertEqual(row["held"], row["restored"])
                self.assertEqual(row["initial"], row["atRelease"])
            self.assertEqual(timelines, list(range(2, 10)))
            rows = {row["order"]: row for row in trial["cases"]}
            for order, repair, charges, reads in (
                ("before", "Applied", 1, 1),
                ("after", "Replayed", 1, 1),
                ("stale", None, 2, 0),
                ("reapply", "Applied", 1, 1),
                ("unpaid", "Applied", 0, 1),
            ):
                result = report["trials"][name][order]
                self.assertEqual(result["repair"], repair)
                self.assertEqual(result["charges"], charges)
                self.assertEqual(result["referenceReads"], reads)
                self.assertEqual(trial["effects"].count(f"{order}/authorize"), charges)
                self.assertEqual(
                    trial["effects"].count(f"{order}/book"), int(order != "unpaid")
                )
                if repair and charges:
                    self.assertEqual(
                        rows[order]["local"]["receipt"], rows[order]["final"]["receipt"]
                    )
            self.assertEqual(
                report["trials"][name]["unpaid"]["payment"], "EscalationRequired"
            )
        self.assertEqual(len(clusters), 3)

    def test_order_recovery_host_corruption(self):
        """Reject a false crash, rollback, release, repair or settlement."""
        study = order_recovery_takeover.HOST_RECOVERY
        folder = PROBE.parent / "order-recovery" / study.directory
        trial = read_trials(folder, ("first",))["first"]
        rows = {row["order"]: row for row in trial["cases"]}
        before, after = rows["before"], rows["after"]
        stale, fixed, unpaid = rows["stale"], rows["reapply"], rows["unpaid"]
        mutations = (
            (before["installer"], "exit", 0, "host exit"),
            (after["installer"]["messages"][0], "boundary", "before", "crash boundary"),
            (after["installed"], "phase", None, "marker revision"),
            (
                after["repair"]["messages"][0],
                "installed",
                "Applied",
                "Replacement host",
            ),
            (fixed["installer"]["messages"][0], "revision", 15, "local confirmation"),
            (fixed["secondLag"], "status", 0, "postmaster exit"),
            (fixed["secondLag"], "received", fixed["secondLag"]["boundary"], "WAL gap"),
            (fixed["secondBefore"], "port", 1, "standby"),
            (fixed["secondReplica"], "revision", 16, "second promotion"),
            (fixed["restored"], "operation", "other", "identity"),
            (fixed["denied"]["messages"][0], "allowed", True, "quarantine"),
            (fixed["held"], "revision", 16, "quarantine"),
            (fixed["repair"]["messages"][0], "confirmed", None, "Replacement host"),
            (
                fixed["recovery"]["messages"][0],
                "confirmed",
                fixed["lag"]["timeline"],
                "confirmation",
            ),
            (fixed["recovery"]["messages"][1], "Invocations", [{}], "action"),
            (fixed, "atRelease", [], "quarantine"),
            (stale, "repair", fixed["repair"], "Stale confirmation"),
            (stale["requests"][2], "hit", True, "key hit"),
            (unpaid["requests"][1], "method", "POST", "lookup"),
            (unpaid["final"], "unresolved", None, "reread"),
            (trial["retained"]["before"], "revision", 0, "Earlier order"),
        )
        self.check_recovery_mutations(trial, study, mutations)

    def test_order_recovery_sdk_guard(self):
        """Require a crash after lookup and a fresh worker that never submits payment."""
        study = order_recovery_takeover.SDK_GUARD
        probe = PROBE.parent / "order-recovery"
        report = order_recovery_takeover.replay(probe, study)
        clusters = set()
        for name, trial in read_trials(probe / study.directory).items():
            clusters.add(trial["cases"][0]["before"]["cluster"])
            rows = {row["order"]: row for row in trial["cases"]}
            for order, posts, charges, reads, bookings in (
                ("retained", 2, 1, 0, 1),
                ("evicted", 2, 2, 0, 1),
                ("guarded", 1, 1, 2, 1),
                ("unpaid", 0, 0, 2, 0),
            ):
                outcome = report["trials"][name][order]
                self.assertEqual(outcome["paymentPosts"], posts)
                self.assertEqual(outcome["referenceReads"], reads)
                self.assertEqual(trial["effects"].count(f"{order}/authorize"), charges)
                self.assertEqual(trial["effects"].count(f"{order}/book"), bookings)
            for order in ("guarded", "unpaid"):
                row = rows[order]
                self.assertEqual(row["interrupted"]["exit"], 137)
                self.assertEqual(row["marked"]["operations"]["authorize"]["lookups"], 0)
                self.assertEqual(row["final"]["operations"]["authorize"]["lookups"], 1)
                self.assertEqual(row["recovery"]["messages"][0]["Invocations"], [])
                self.assertFalse(row["final"]["dispatched"])
            self.assertEqual(
                rows["guarded"]["final"]["receipt"], rows["guarded"]["local"]["receipt"]
            )
            self.assertEqual(
                rows["unpaid"]["final"]["operations"]["authorize"]["status"],
                "EscalationRequired",
            )
        self.assertEqual(len(clusters), 3)

    def test_order_recovery_sdk_guard_corruption(self):
        """Reject missing interruption, manufactured dispatch or incorrect recovery evidence."""
        study = order_recovery_takeover.SDK_GUARD
        folder = PROBE.parent / "order-recovery" / study.directory
        trial = read_trials(folder, ("first",))["first"]
        rows = {row["order"]: row for row in trial["cases"]}
        paid, unpaid = rows["guarded"], rows["unpaid"]
        interrupted = paid["interrupted"]
        first = interrupted["messages"][1]
        resumed = paid["recovery"]["messages"][0]
        mutations = (
            (interrupted, "exit", 0, "interrupted worker"),
            (interrupted, "worker", paid["recovery"]["worker"], "distinct replacement"),
            (paid["marked"], "fence", 1, "checkpoint"),
            (paid["marked"], "revision", paid["cut"]["revision"], "checkpoint"),
            (paid["marked"], "receipt", paid["local"]["receipt"], "checkpoint"),
            (paid["marked"]["operations"]["authorize"], "lookups", 1, "checkpoint"),
            (paid, "atCrash", paid["initial"], "repeat only"),
            (first["lookup"], "phase", "PreCall", "repeat only"),
            (first, "Invocations", [{}], "repeat only"),
            (resumed, "Invocations", [{}], "repeat only"),
            (resumed, "Lookups", [], "repeat only"),
            (paid["final"], "dispatched", True, "invented dispatch"),
            (paid["final"], "recovery", None, "checkpoint"),
            (paid["requests"][3], "method", "POST", "lookup"),
            (unpaid["requests"][2], "status", 200, "lookup"),
            (unpaid["final"], "unresolved", None, "unresolved"),
            (rows["evicted"], "interrupted", interrupted, "ordinary control"),
        )
        self.check_recovery_mutations(trial, study, mutations)

    def test_order_recovery_claim_loss(self):
        """Compare the same pending payment state with and without host-directed lookup."""
        study = order_recovery_takeover.CLAIM_LOSS
        probe = PROBE.parent / "order-recovery"
        report = order_recovery_takeover.replay(probe, study)
        clusters = set()
        for name, trial in read_trials(probe / study.directory).items():
            rows = trial["cases"]
            clusters.add(rows[0]["before"]["cluster"])
            self.assertEqual([r["lag"]["timeline"] for r in rows], [2, 3, 4, 5])
            for row in rows:
                payment = row["cut"]["operations"]["authorize"]
                self.assertEqual(
                    (payment["status"], payment["attempts"]), ("Pending", 0)
                )
                (invocation,) = row["recovery"]["messages"][0]["Invocations"]
                self.assertEqual(invocation["ordinal"], 1)
                self.assertEqual(row["cut"]["revision"], row["replica"]["revision"])
            by_order = {r["order"]: r for r in rows}
            self.assertEqual(
                by_order["guarded"]["cut"]["operations"]["authorize"],
                by_order["unpaid"]["cut"]["operations"]["authorize"],
            )
            for order, posts, charges, reads in (
                ("retained", 2, 1, 0),
                ("evicted", 2, 2, 0),
                ("guarded", 1, 1, 1),
                ("unpaid", 0, 0, 2),
            ):
                result = report["trials"][name][order]
                self.assertEqual(
                    (
                        result["paymentPosts"],
                        result["charges"],
                        result["referenceReads"],
                    ),
                    (posts, charges, reads),
                )
                self.assertEqual(trial["effects"].count(f"{order}/authorize"), charges)
                self.assertEqual(
                    trial["effects"].count(f"{order}/book"), int(order != "unpaid")
                )
            self.assertEqual(
                report["trials"][name]["unpaid"]["payment"], "EscalationRequired"
            )
        self.assertEqual(len(clusters), 3)

    def test_order_recovery_claim_loss_corruption(self):
        """Reject false claim loss, a fabricated host signal or a concealed second charge."""
        study = order_recovery_takeover.CLAIM_LOSS
        folder = PROBE.parent / "order-recovery" / study.directory
        trial = read_trials(folder, ("first",))["first"]
        rows = {row["order"]: row for row in trial["cases"]}
        guarded, evicted, unpaid = (
            rows[name] for name in ("guarded", "evicted", "unpaid")
        )
        resumed = guarded["recovery"]["messages"][0]["Invocations"][0]
        initial = guarded["start"]["messages"][0]
        mutations = (
            (initial, "writes", initial["writes"][1:], "dispatch"),
            (initial, "Invocations", [], "invocation"),
            (
                guarded["replica"],
                "revision",
                guarded["local"]["revision"],
                "Standby changed",
            ),
            (guarded["lag"], "received", guarded["lag"]["boundary"], "WAL gap"),
            (guarded["final"]["operations"]["authorize"], "attempts", 2, "checkpoint"),
            (resumed, "ordinal", 2, "ordinal"),
            (resumed, "reconcileFirst", False, "host policy"),
            (resumed, "key", "changed", "payment key"),
            (guarded["requests"][2], "keyPresent", True, "lookup"),
            (guarded["requests"][2], "receipt", evicted["local"]["receipt"], "lookup"),
            (rows["retained"]["requests"][2], "hit", False, "key hit"),
            (
                evicted["requests"][2],
                "effect",
                evicted["requests"][1]["effect"],
                "charge identity",
            ),
            (evicted["requests"][2], "key", "changed", "HTTP payment key"),
            (unpaid["requests"][1], "method", "POST", "lookup"),
            (unpaid["final"], "unresolved", None, "unresolved"),
            (unpaid, "ledger", [*unpaid["ledger"], "book"], "booking"),
            (
                trial,
                "effects",
                list(dict.fromkeys(trial["effects"])),
                "Provider effects",
            ),
        )
        self.check_recovery_mutations(trial, study, mutations)

    def test_order_recovery_payment_reference(self):
        """Correlate one original charge with recovered receipts or durable escalation."""
        study = order_recovery_takeover.PAYMENT_REFERENCE
        probe = PROBE.parent / "order-recovery"
        report = order_recovery_takeover.replay(probe, study)
        clusters = set()
        for name, trial in read_trials(probe / study.directory).items():
            clusters.add(trial["cases"][0]["before"]["cluster"])
            self.assertEqual([r["lag"]["timeline"] for r in trial["cases"]], [2, 3, 4])
            for row in trial["cases"]:
                order = row["order"]
                result = report["trials"][name][order]
                self.assertEqual(result["paymentPosts"], 1)
                self.assertEqual(trial["effects"].count(f"{order}/authorize"), 1)
                self.assertEqual(row["local"]["revision"] - row["cut"]["revision"], 3)
                self.assertEqual(
                    row["cut"]["operations"]["authorize"]["status"], "Claimed"
                )
                self.assertEqual(row["evicted"], row["requests"][1]["key"])
                reads = [r for r in row["requests"] if r["method"] == "GET"]
                self.assertTrue(
                    all(not r["key"] and not r["keyPresent"] for r in reads)
                )
                if order == "offline":
                    self.assertEqual(result["lookupResponses"], [503, 503])
                    self.assertEqual(result["payment"], "EscalationRequired")
                    self.assertNotIn(f"{order}/book", trial["effects"])
                    self.assertIsNone(result["receipt"])
                else:
                    self.assertEqual(
                        result["lookupResponses"],
                        [200] if order == "visible" else [404, 200],
                    )
                    self.assertEqual(result["receipt"], row["local"]["receipt"])
                    self.assertEqual(result["terminal"], "Completed")
                    self.assertEqual(trial["effects"].count(f"{order}/book"), 1)
        self.assertEqual(len(clusters), 3)

    def test_order_recovery_payment_reference_corruption(self):
        """Reject reused keys, mismatched or fabricated receipts and hidden extra charges."""
        study = order_recovery_takeover.PAYMENT_REFERENCE
        folder = PROBE.parent / "order-recovery" / study.directory
        trial = read_trials(folder, ("first",))["first"]
        cases = {row["order"]: row for row in trial["cases"]}
        visible, delayed, offline = (
            cases[k] for k in ("visible", "delayed", "offline")
        )
        read = visible["requests"][2]
        mutations = (
            (visible, "evicted", None, "key evicted"),
            (visible["cut"], "receipt", read["receipt"], "Standby changed"),
            (read, "reference", "wrong-order", "reference lookup"),
            (read, "method", "POST", "reference lookup"),
            (read, "key", visible["evicted"], "reference lookup"),
            (read, "keyPresent", True, "reference lookup"),
            (read, "receipt", delayed["local"]["receipt"], "reference lookup"),
            (delayed["requests"][2], "status", 200, "reference lookup"),
            (delayed["final"], "failureCode", None, "lookup failure"),
            (delayed["final"], "receipt", None, "stored payment"),
            (offline["final"], "unresolved", None, "lookup failure"),
            (offline["final"], "receipt", read["receipt"], "stored payment"),
            (offline, "replay", visible["replay"], "Unresolved payment"),
            (offline, "ledger", [*offline["ledger"], "book"], "call order"),
            (
                offline,
                "requests",
                [*offline["requests"], offline["requests"][1]],
                "request count",
            ),
            (
                trial,
                "effects",
                [*trial["effects"], "offline/authorize"],
                "Provider effects",
            ),
        )
        self.check_recovery_mutations(trial, study, mutations)

    def test_order_recovery_dispatch_loss(self):
        """Count actual provider submissions and effects separately across fresh clusters."""
        probe = PROBE.parent / "order-recovery"
        study = order_recovery_takeover.DISPATCH_LOSS
        report = order_recovery_takeover.replay(probe, study)
        clusters = set()
        for name, trial in read_trials(probe / study.directory).items():
            clusters.add(trial["cases"][0]["before"]["cluster"])
            self.assertEqual([r["lag"]["timeline"] for r in trial["cases"]], [2, 3, 4])
            for row in trial["cases"]:
                order = row["order"]
                lookup = order == "receipt-only"
                charges = 2 if order == "key-evicted" else 1
                payments = [c for c in row["requests"] if c["action"] == "authorize"]
                self.assertEqual(
                    [p["method"] for p in payments],
                    ["POST", "GET" if lookup else "POST"],
                )
                self.assertEqual(len({p["key"] for p in payments}), 1)
                self.assertEqual(len({p["effect"] for p in payments}), charges)
                self.assertEqual(trial["effects"].count(f"{order}/authorize"), charges)
                self.assertEqual(
                    row["local"]["revision"] - row["cut"]["revision"],
                    1 if lookup else 3,
                )
                self.assertEqual(row["final"]["terminal"], "Completed")
                self.assertEqual(report["trials"][name][order]["charges"], charges)
        self.assertEqual(len(clusters), 3)

    def test_order_recovery_dispatch_loss_corruption(self):
        """Reject fabricated dispatch loss, key changes and concealed duplicate effects."""
        study = order_recovery_takeover.DISPATCH_LOSS
        folder = PROBE.parent / "order-recovery" / study.directory
        trial = read_trials(folder, ("first",))["first"]
        cases = {row["order"]: row for row in trial["cases"]}
        row = cases["dispatch-lost"]
        lost = cases["key-evicted"]
        message = row["start"]["messages"][0]
        writes = message["writes"]
        retry = row["requests"][2]
        mutations = (
            (row["start"], "exit", 0, "exit"),
            (message, "writes", [writes[0], writes[-1]], "dispatch"),
            (
                message,
                "writes",
                [{**writes[0], "lease": "acquire"}, *writes[1:]],
                "Ambiguous",
            ),
            (writes[1], "disposition", "Applied", "reacquisition"),
            (writes[2], "revision", writes[0]["revision"], "locally applied"),
            (writes[0], "status", "Acknowledged", "dispatch"),
            (writes[-1], "commit", writes[0]["commit"], "commit identity"),
            (writes[-1], "disposition", "Replayed", "locally applied"),
            (row["replica"], "revision", row["local"]["revision"], "Standby changed"),
            (row["lag"], "received", row["lag"]["boundary"], "WAL gap"),
            (row["final"]["operations"]["authorize"], "attempts", 1, "checkpoint"),
            (row["requests"][3], "key", retry["key"], "Key reused"),
            (retry, "key", "changed", "payment key"),
            (retry, "hit", False, "provider hit"),
            (cases["receipt-only"]["requests"][2], "method", "POST", "HTTP method"),
            (lost, "evicted", None, "eviction"),
            (
                lost["requests"][2],
                "effect",
                lost["requests"][1]["effect"],
                "effect identity",
            ),
            (lost, "ledger", row["ledger"], "provider history"),
            (
                trial,
                "effects",
                list(dict.fromkeys(trial["effects"])),
                "Provider ledger",
            ),
        )
        self.check_recovery_mutations(trial, study, mutations)

    def test_order_recovery_lag(self):
        """Reconcile exactly one lost acknowledged revision without resubmitting any action."""
        probe = PROBE.parent / "order-recovery"
        report = order_recovery_takeover.replay(probe, order_recovery_takeover.LAG)
        clusters = set()
        for name, trial in read_trials(probe / "lag").items():
            rows = trial["cases"]
            clusters.add(rows[0]["before"]["cluster"])
            self.assertEqual([r["lag"]["timeline"] for r in rows], [2, 3, 4])
            ledger = Counter(call for row in rows for call in row["ledger"])
            self.assertEqual(ledger["found-authorize"], 1)
            for action in ("reserve", "authorize", "book"):
                self.assertEqual(ledger[action], 3)
                self.assertEqual(ledger["applied-" + action], 3)
            for row in rows:
                self.assertEqual(row["local"]["revision"], row["cut"]["revision"] + 1)
                self.assertEqual(row["replica"], row["cut"])
                self.assertEqual(row["cut"]["terminal"], "None")
                self.assertEqual(row["final"]["terminal"], "Completed")
                self.assertEqual(row["final"]["fence"], 2)
            results = report["trials"][name]
            self.assertEqual(results["finish-lost"]["localTerminal"], "Completed")
            self.assertEqual(results["payment-lost"]["lookups"], 1)
            self.assertEqual(results["admit-lost"]["payment"], "Acknowledged")
        self.assertEqual(len(clusters), 3)

    def test_order_recovery_lag_corruption(self):
        """Reject false local success, continued streaming, changed replies and duplicate calls."""
        folder = PROBE.parent / "order-recovery/lag"
        trial = read_trials(folder, ("first",))["first"]
        cases = {row["order"]: row for row in trial["cases"]}
        row = cases["payment-lost"]
        write = row["start"]["messages"][0]
        log = row["lag"]
        mutations = (
            (row["start"], "exit", 0, "worker exit"),
            (write, "disposition", "Replayed", "local commit"),
            (write, "revision", write["prior"], "local commit"),
            (row["local"], "revision", write["prior"], "local commit"),
            (row["replica"], "fence", 2, "standby snapshot"),
            (cases["finish-lost"]["local"], "terminal", "None", "inconsistent"),
            (cases["admit-lost"]["local"], "inbox", 1, "inconsistent"),
            (log, "received", log["boundary"], "WAL gap"),
            (log, "replayed", row["before"]["flushed"], "WAL gap"),
            (log, "pause", "paused", "WAL gap"),
            (log, "controller", 0, "postmaster"),
            (write["split"], "start", log["boundary"], "WAL gap"),
            (write["split"], "received", "0/0", "WAL gap"),
            (row, "ledger", [*row["ledger"], "authorize"], "provider calls"),
            (row["final"], "fence", 1, "inconsistent"),
            (trial["retained"]["admit-lost"], "inbox", 2, "Earlier order"),
        )
        self.check_recovery_mutations(trial, order_recovery_takeover.LAG, mutations)

    def test_order_recovery_promotion(self):
        """Verify a continuous chain of six promotions per independent PostgreSQL cluster."""
        self.check_server_orders(order_recovery_takeover.PROMOTION)

    def test_order_recovery_promotion_corruption(self):
        """Reject wrong standbys, reused timelines and promotion without durable WAL."""
        folder = PROBE.parent / "order-recovery/promotion"
        trial = read_trials(folder, ("first",))["first"]
        cases = {row["order"]: row for row in trial["cases"]}
        row = cases["payment-after"]
        before, log = row["before"], row["promotion"]
        mutations = (
            (before, "standbyCluster", "1", "standby"),
            (before, "standbyStarted", before["started"], "standby"),
            (before, "standbyFsync", "off", "standby"),
            (before, "standbyFullPages", "off", "standby"),
            (before, "sender", before["nextPort"], "source"),
            (before, "inRecovery", False, "standby"),
            (before, "receivedTimeline", 0, "timeline"),
            (log, "port", before["port"], "standby"),
            (log, "timeline", before["timeline"], "timeline"),
            (log, "current", log["prior"], "postmaster"),
            (log, "prior", 90000, "history"),
            (log, "inRecovery", True, "postmaster"),
            (log, "received", before["flushed"], "standby WAL"),
            (log, "flushed", log["applied"], "standby WAL"),
            (log, "replayed", log["boundary"], "unapplied"),
            (log, "applied", log["replayed"], "unapplied"),
            (log, "pause", "not paused", "unapplied"),
            (cases["payment-before"]["promotion"], "pause", "paused", "pause"),
            (trial["retained"]["admit-before"], "fence", 0, "Earlier order"),
        )
        self.check_recovery_mutations(trial, order_recovery_takeover.PROMOTION, mutations)

    def test_order_recovery_restart(self):
        """Count durable writes, queued replies and provider calls across real server exits."""
        self.check_server_orders(order_recovery_takeover.RESTART)

    def check_server_orders(self, study):
        """Count the actual effects and compare all six before/after commit decisions."""
        probe = PROBE.parent / "order-recovery"
        report = order_recovery_takeover.replay(probe, study)
        clusters = set()
        for name, trial in read_trials(probe / study.directory).items():
            rows = trial["cases"]
            clusters.add(rows[0]["before"]["cluster"])
            self.assertEqual(len({row[study.directory]["current"] for row in rows}), 6)
            if study is order_recovery_takeover.PROMOTION:
                self.assertEqual(
                    [row["promotion"]["timeline"] for row in rows], list(range(2, 8))
                )
                self.assertEqual(
                    Counter(row["promotion"]["pause"] for row in rows),
                    {"paused": 3, "not paused": 3},
                )
            self.assertEqual(
                Counter(
                    row["cut"]["revision"] - row["start"]["messages"][0]["revision"]
                    for row in rows
                ),
                {0: 3, 1: 3},
            )
            ledger = Counter(call for row in rows for call in row["ledger"])
            self.assertEqual(ledger["found-authorize"], 1)
            for action in ("reserve", "authorize", "book"):
                self.assertEqual(ledger[action], 6)
                self.assertEqual(ledger["applied-" + action], 6)
            results = report["trials"][name]
            self.assertEqual(
                Counter(r["workerResult"] for r in results.values()),
                {"CommitOutcomeUnknown": 6},
            )
            self.assertEqual(Counter(r["terminal"] for r in results.values()), {"Completed": 6})
            self.assertEqual(results["admit-before"]["payment"], "Acknowledged")
            self.assertEqual(results["admit-after"]["payment"], "Dispositioned")
        self.assertEqual(len(clusters), 3)

    def test_order_recovery_restart_corruption(self):
        """Reject a false crash, a broken WAL chain or loss of an earlier order."""
        folder = PROBE.parent / "order-recovery/restart"
        trial = read_trials(folder, ("first",))["first"]
        rows = {row["order"]: row for row in trial["cases"]}
        queued = rows["admit-after"]
        log = queued["restart"]
        fault = queued["start"]["messages"][0]["failure"]
        mutations = (
            (queued["before"], "fsync", "off", "cluster"),
            (queued["before"], "fullPages", "off", "cluster"),
            (log, "cluster", "1", "cluster"),
            (log, "started", queued["before"]["started"], "postmaster"),
            (log, "current", log["prior"], "postmaster"),
            (log, "prior", 90000, "history"),
            (log, "status", 0, "postmaster"),
            (log, "barrier", "advisory", "backend"),
            (log, "backend", 90001, "backend"),
            (log, "inRecovery", True, "postmaster"),
            (log, "redoStart", "0/1", "redo"),
            (log, "redoEnd", log["redoStart"], "redo"),
            (log, "flushed", "invalid", "WAL"),
            (fault, "attempts", ["disconnect", "55000", "55000"], "retry"),
            (queued["cut"], "inbox", 1, "checkpoint"),
            (queued["cut"], "consumed", 2, "checkpoint"),
            (rows["admit-before"]["cut"], "inbox", 2, "checkpoint"),
            (trial["retained"]["admit-before"], "revision", 0, "Earlier order"),
        )
        self.check_recovery_mutations(trial, order_recovery_takeover.RESTART, mutations)

    def test_order_recovery_commit_loss(self):
        """Reconcile client uncertainty with persisted progress and provider-side effects."""
        probe = PROBE.parent / "order-recovery"
        study = order_recovery_takeover.COMMIT_LOSS
        report = order_recovery_takeover.replay(probe, study)
        for name, trial in read_trials(probe / "commit-loss").items():
            outcomes = Counter()
            calls = Counter()
            for row in trial["cases"]:
                observed = report["trials"][name][row["order"]]
                self.assertEqual(observed["terminal"], "Completed")
                calls.update(row["ledger"])
                message = row["start"]["messages"][0]
                if message["steps"] == ["CommitOutcomeUnknown"]:
                    delta = row["cut"]["revision"] - message["revision"]
                    outcomes["committed" if delta else "rolled back"] += 1
                else:
                    outcomes[message["failure"]["attempts"][-1]] += 1
            self.assertEqual(
                outcomes, {"committed": 2, "rolled back": 2, "Applied": 1, "Replayed": 1}
            )
            for action in ("reserve", "authorize", "book"):
                self.assertEqual(calls[action], 6)
                self.assertEqual(calls["applied-" + action], 6)
            self.assertEqual(calls["found-authorize"], 1)

    def test_order_recovery_commit_loss_corruption(self):
        """Reject false cut points, fabricated recoveries, missing receipts and extra calls."""
        probe = PROBE.parent / "order-recovery/commit-loss"
        trial = read_trials(probe, ("first",))["first"]
        cases = {row["order"]: row for row in trial["cases"]}
        paid = cases["payment-after"]
        lost = cases["payment-before"]
        finish = cases["finish-before"]
        brief = cases["brief-after"]["start"]["messages"][0]["failure"]
        message = paid["start"]["messages"][0]
        for obj, key, bad, expected in (
            (brief, "attempts", ["disconnect", "Applied"], "retry sequence"),
            (message["failure"], "barrier", "advisory", "boundary"),
            (message["failure"], "closed", False, "failure"),
            (message, "steps", ["Applied"], "worker result"),
            (paid["cut"], "revision", message["revision"], "durable checkpoint"),
            (paid["cut"]["operations"]["authorize"], "acknowledged", None, "checkpoint"),
            (lost["final"]["operations"]["authorize"], "lookups", 0, "checkpoint"),
            (lost, "completed", paid["completed"], "provider"),
            (lost["final"], "fence", 1, "checkpoint"),
            (finish["cut"], "consumed", 3, "checkpoint"),
            (finish["final"], "bound", False, "checkpoint"),
            (finish["after"], "revision", 0, "replay"),
            (finish, "ledger", finish["ledger"] + ["book"], "provider"),
            (cases["finish-after"]["final"], "fence", 2, "mutated"),
        ):
            with self.subTest(field=key, expected=expected):
                original = obj[key]
                obj[key] = bad
                try:
                    with self.assertRaisesRegex(ValueError, expected):
                        order_recovery_takeover.checked_trial(
                            trial, 0, order_recovery_takeover.COMMIT_LOSS
                        )
                finally:
                    obj[key] = original

    def test_order_recovery_intervention(self):
        """Account for every remaining charge and reservation directly from the provider."""
        probe = PROBE.parent / "order-recovery"
        study = order_recovery_takeover.INTERVENTION
        report = order_recovery_takeover.replay(probe, study)
        balances = Counter()
        audits = Counter()
        for name, trial in read_trials(probe / "intervention").items():
            for row in trial["cases"]:
                events = row["ledger"]
                actions = Counter(e["action"] for e in events)
                audits.update(e["code"] for e in events if e["action"] == "audit")
                charged = actions["applied-authorize"] - actions["applied-revoke"]
                held = actions["applied-reserve"] - actions["applied-release"]
                self.assertEqual(actions["book"], 0)
                result = report["trials"][name][row["order"]]
                self.assertEqual(result["intervention"], bool(charged or held))
                balances[charged, held] += 1
        self.assertEqual(balances, {(0, 0): 6, (1, 1): 6, (0, 1): 3})
        self.assertEqual(audits, {503: 18, 200: 6, 409: 3})

    def test_order_recovery_intervention_corruption(self):
        """Reject unsafe releases, early progress and forged or overwritten decisions."""
        probe = PROBE.parent / "order-recovery/intervention"
        trial = read_trials(probe, ("first",))["first"]
        rows = {row["order"]: row for row in trial["cases"]}
        held = rows["hold-revoke"]
        denied = rows["deny-revoke"]
        blocked = held["probes"][1]
        decision = held["recovery"]["messages"][0]
        late = rows["hold-denial"]["replay"]["messages"][0]
        for target, key, value, message in (
            (denied, "ledger", denied["ledger"] + [{"action": "release"}], "premature"),
            (denied["final"], "mode", "Cancelled", "refusal"),
            (held["cut"]["operations"], "revoke", "Dispositioned", "persisted"),
            (blocked, "elapsedMs", 1000, "unavailable"),
            (blocked["checkpoint"], "revision", 0, "unavailable"),
            (decision, "outcome", "hold-release/revoke", "decision"),
            (decision, "evidence", "wrong-ticket", "decision"),
            (decision, "stale", "Applied", "decision"),
            (decision, "duplicate", "Applied", "decision"),
            (decision, "conflict", "Replayed", "decision"),
            (late, "last", 0, "decision"),
            (held["final"], "fence", 1, "takeover"),
            (held["after"], "revision", 0, "Terminal"),
        ):
            with self.subTest(key=key, value=value):
                original = target[key]
                target[key] = value
                try:
                    with self.assertRaisesRegex(ValueError, message):
                        order_recovery_takeover.checked_trial(
                            trial, 0, order_recovery_takeover.INTERVENTION
                        )
                finally:
                    target[key] = original

    def test_order_recovery_cancellation(self):
        """Count net effects independently from SDK status and compensation reports."""
        probe = PROBE.parent / "order-recovery"
        study = order_recovery_takeover.CANCELLATION
        report = order_recovery_takeover.replay(probe, study)
        totals = Counter()
        for name, trial in read_trials(probe / "cancellation").items():
            for row in trial["cases"]:
                events = [event["action"] for event in row["ledger"]]
                totals.update(events)
                self.assertNotIn("book", events)
                self.assertEqual(events.count("applied-reserve"), 1)
                self.assertEqual(events.count("applied-release"), 1)
                self.assertEqual(
                    events.count("applied-authorize"), events.count("applied-revoke")
                )
                if "applied-revoke" in events:
                    self.assertLess(
                        events.index("applied-revoke"), events.index("applied-release")
                    )
                self.assertEqual(
                    report["trials"][name][row["order"]]["terminal"], "Cancelled"
                )
        self.assertEqual(totals["cancel"], 18)
        self.assertEqual(totals["applied-authorize"], 15)
        self.assertEqual(totals["declined"], 3)
        self.assertEqual(totals["timeout"], 3)

    def test_order_recovery_cancellation_corruption(self):
        """Reject a misplaced cancel, wrong receipt, lost correction or duplicate effect."""
        folder = PROBE.parent / "order-recovery/cancellation"
        trial = read_trials(folder, ("first",))["first"]
        cases = {row["order"]: row for row in trial["cases"]}
        queued = cases["queued"]["start"]["messages"][0]
        crash = cases["crash-revoke"]
        release = cases["crash-release"]
        payment = cases["lost"]["start"]["messages"][-1]
        entry = next(item for item in crash["ledger"] if item["action"] == "revoke")
        late = cases["early"]["ledger"].copy()
        cancel = next(item for item in late if item["action"] == "cancel")
        late.remove(cancel)
        late.append(cancel)
        for target, key, bad, message in (
            (queued, "queued", 0, "boundary"),
            (queued, "duplicate", "Applied", "boundary"),
            (cases["early"], "ledger", late, "service order"),
            (entry, "payload", "crash-revoke/reserve", "receipt"),
            (crash["start"], "exit", 0, "interruption"),
            (crash["cut"]["operations"], "revoke", "Dispositioned", "interruption"),
            (release["final"], "fence", release["cut"]["fence"], "recovery"),
            (
                release,
                "ledger",
                release["ledger"] + [{"action": "release"}],
                "service order",
            ),
            (payment["operations"]["authorize"], "lookups", 0, "terminal"),
            (payment["effects"]["authorize"], "correction", "release", "compensation"),
            (payment, "consumed", 0, "terminal"),
            (cases["refused"]["after"], "revision", -1, "Replay"),
        ):
            with self.subTest(field=key, message=message):
                original = target[key]
                target[key] = bad
                try:
                    with self.assertRaisesRegex(ValueError, message):
                        order_recovery_takeover.checked_trial(
                            trial, 0, order_recovery_takeover.CANCELLATION
                        )
                finally:
                    target[key] = original

    def test_order_recovery_contenders(self):
        """Cross-check worker counts and the extra lookup after each interruption."""
        probe = PROBE.parent / "order-recovery"
        study = order_recovery_takeover.CONTENDERS
        report = order_recovery_takeover.replay(probe, study)
        totals = Counter()
        for name, data in read_trials(probe / "contenders").items():
            for race in data["races"]:
                case = race["order"]
                result = report["trials"][name][case]
                lookups = [
                    call
                    for call in data["history"][case]
                    if call in ("found-authorize", "absent-authorize")
                ]
                self.assertEqual(result["providerLookups"], len(lookups))
                self.assertEqual(result["committedReconciliations"], 1)
                for phase in race["rounds"]:
                    for entry in phase["contest"]["attempts"]:
                        totals[entry["claim"]["disposition"]] += 1
                        if entry["exit"] == 78:
                            totals["crash"] += 1
        self.assertEqual(totals, {"Applied": 18, "RevisionConflict": 54, "crash": 6})

    def test_order_recovery_contender_corruption(self):
        """Reject false races, false exits, lost lookups and late overwrites."""
        folder = PROBE.parent / "order-recovery/contenders"
        trial = read_trials(folder, ("first",))["first"]
        race = next(r for r in trial["races"] if r["order"] == "paid-crash")
        first, second = (phase["contest"] for phase in race["rounds"])
        winner = next(a for a in first["attempts"] if a["exit"] == 78)
        loser = next(a for a in first["attempts"] if a["exit"] == 0)
        last = max(first["attempts"], key=lambda a: a["claim"]["end"])
        earliest_end = min(a["claim"]["end"] for a in first["attempts"])
        history = trial["history"]["paid-crash"].copy()
        history.remove("found-authorize")
        for target, key, bad, message in (
            (loser["claim"], "disposition", "Applied", "exactly one"),
            (loser["ready"], "revision", -1, "revision"),
            (first, "released", 0, "barrier"),
            (last["claim"], "begin", earliest_end, "overlap"),
            (loser["outcome"], "http", 1, "Losing contender"),
            (winner, "exit", 0, "Missing crash"),
            (winner["outcome"], "lookup", 404, "Missing crash"),
            (first["saved"], "lookups", 1, "Interrupted observation"),
            (second["saved"], "fence", first["saved"]["fence"], "new fence"),
            (trial["history"], "paid-crash", history, "provider history"),
            (trial["actors"]["paid-crash"], 3, winner["worker"], "provider history"),
            (race["late"], "steps", ["Applied"], "worker outcome"),
            (race["final"], "revision", -1, "Late return"),
        ):
            with self.subTest(field=key, message=message):
                original = target[key]
                target[key] = bad
                try:
                    with self.assertRaisesRegex(ValueError, message):
                        order_recovery_takeover.checked_trial(
                            trial, 0, order_recovery_takeover.CONTENDERS
                        )
                finally:
                    target[key] = original

    def test_order_recovery_takeover(self):
        """An expired owner loses its fence and only a confirmed absence allows retry."""
        report = order_recovery_takeover.replay(PROBE.parent / "order-recovery")
        self.assertEqual(len(report["trials"]), 3)
        for trial in report["trials"].values():
            self.assertEqual(trial["live"]["winner"], "original")
            for name in ("paused", "absent"):
                self.assertEqual(trial[name]["winner"], "replacement")
                before, after = trial[name]["fence"]
                self.assertGreater(after, before)
                self.assertEqual(trial[name]["reconciliations"], 1)
            self.assertEqual(trial["paused"]["attempts"], 1)
            self.assertEqual(trial["absent"]["attempts"], 2)

    def test_order_recovery_takeover_corruption(self):
        """Reject spurious ownership, a repeated charge, a stale write and a noisy replay."""
        folder = PROBE.parent / "order-recovery/takeover"
        trial = read_trials(folder, ("first",))["first"]
        live, paused, absent = trial["races"]
        for target, key, bad, message in (
            (live["held"], "renewed", live["before"]["renewed"], "ownership"),
            (live["replacement"], "steps", ["Applied"], "worker outcome"),
            (paused["late"], "steps", ["Applied"], "worker outcome"),
            (paused["final"], "revision", paused["final"]["revision"] + 1, "Stale"),
            (paused["replay"], "http", 1, "replay"),
            (
                trial["history"],
                "paused",
                trial["history"]["paused"] + ["authorize"],
                "history",
            ),
            (trial["actors"]["absent"], 2, absent["late"]["worker"], "calling worker"),
            (absent["replacement"], "attempts", 1, "evidence"),
            (absent["after"], "owner", absent["late"]["worker"], "replay"),
        ):
            with self.subTest(key=key, message=message):
                original = target[key]
                target[key] = bad
                with self.assertRaisesRegex(ValueError, message):
                    order_recovery_takeover.checked_trial(trial, 0)
                target[key] = original

    def test_order_recovery_serial(self):
        """Independently reconstruct matched latencies and equal-work rate ratios."""
        probe = PROBE.parent / "order-recovery"
        report = order_recovery_serial.replay(probe)["all"]
        ratios, rates = [], []
        for trial in read_trials(probe / "parallel/cache/serial").values():
            rounds = {}
            leads = Counter()
            for pair in trial["pairs"]:
                rows = [pair[slot]["row"] for slot in ("first", "second")]
                if rows[0]["replay"]:
                    continue
                case, leader, step, _ = rows[0]["order"].split("-")
                leads[case, leader] += 1
                before, after = sorted(rows, key=lambda r: r["order"])
                ratios.append(after["elapsed"] / before["elapsed"])
                totals = rounds.setdefault(step, [0, 0])
                totals[0] += before["elapsed"]
                totals[1] += after["elapsed"]
            self.assertEqual(len(leads), 6)
            self.assertEqual(set(leads.values()), {24})
            rates.extend(a / b for a, b in rounds.values())
        self.assertEqual((len(ratios), len(rates)), (432, 18))
        self.assertAlmostEqual(
            report["paired"]["elapsedMs"]["pairedRatio"], median(ratios)
        )
        self.assertAlmostEqual(report["serviceRateRatio"], median(rates))

    def test_order_recovery_host_windows(self):
        """Only retain samples inside a batch under both extreme clock alignments."""
        # The last batch must end by 20 s. It starts 8 s after the restart,
        # which must be at least 4 s after the initial host snapshot.
        batch = {"start": 108_000_000_000, "elapsed": 6_000_000_000}
        data = {
            "resources": {
                "before": {"timeNs": 0},
                "after": {"timeNs": 20_000_000_000},
                "physicalHost": {
                    "cores": 10,
                    "during": [
                        {"timeNs": t * 10**9, "otherTenths": t * 100}
                        for t in (13, 15, 17, 19)
                    ],
                },
            },
            "restart": {"begin": 100_000_000_000},
            "batches": [batch],
        }
        self.assertEqual(order_recovery_serial.host_samples(data, batch), [15, 17])

    def test_order_recovery_serial_corruption(self):
        """Reject a substituted adapter, overlapping workers and a broken ledger."""
        folder = PROBE.parent / "order-recovery/parallel/cache/serial"
        manifest = read_json(folder / "inputs.json")
        trial = read_trials(folder, ("first",))["first"]
        check = order_recovery_serial.checked_pairs
        first = trial["pairs"][0]["first"]["row"]
        second = trial["pairs"][0]["second"]["row"]
        for target, key, bad, message in (
            (
                trial["candidateBuild"],
                "adapter",
                trial["baselineBuild"]["adapter"],
                "Wrong worker",
            ),
            (second, "begin", first["begin"] + first["elapsed"] - 1, "Overlapping"),
            (trial["history"], first["order"], [], "Wrong service history"),
        ):
            with self.subTest(key=key):
                original = target[key]
                target[key] = bad
                with self.assertRaisesRegex(ValueError, message):
                    check(trial, 0, manifest)
                target[key] = original

    def test_order_recovery_parallel_cache(self):
        """Require identical shared-adapter clients and independently pair load medians."""
        probe = PROBE.parent / "order-recovery"
        report = order_recovery_parallel.replay(probe, study="cache")
        folder = probe / "parallel/cache"
        before, after = (
            read_json(folder / role / "inputs.json")
            for role in ("baseline", "candidate")
        )
        self.assertNotEqual(before["sdk"], after["sdk"])
        self.assertEqual(before["sources"], after["sources"])
        self.assertEqual(
            before["sources"], read_json(probe / "parallel/inputs.json")["sources"]
        )
        samples = {}
        for role in ("baseline", "candidate"):
            trials = [
                trial
                for series in (folder, folder / "repeat")
                for trial in read_trials(series / role).values()
            ]
            self.assertEqual(len(trials), 6)
            for width in (1, 4, 8):
                medians = []
                for trial in trials:
                    for batch in trial["batches"]:
                        if batch["round"] < 0 or batch["width"] != width:
                            continue
                        durations = [
                            sum(
                                c["elapsed"]
                                for c in row["calls"]
                                if c["kind"] == "load"
                            )
                            for lane in batch["lanes"]
                            for row in lane
                        ]
                        self.assertEqual(len(durations), 24)
                        medians.append(median(durations))
                self.assertEqual(len(medians), 18)
                samples[role, width] = medians
        for width in (1, 4, 8):
            ratios = [
                new / old
                for new, old in zip(
                    samples["candidate", width], samples["baseline", width], strict=True
                )
            ]
            result = report["paired"][str(width)]["loadMs"]
            self.assertAlmostEqual(result["pairedRatio"], median(ratios))
            self.assertEqual(result["faster"], sum(x < 1 for x in ratios))
            before, after = (
                arm["widths"][str(width)]["batchNs"]
                for arm in report["timings"].values()
            )
            self.assertAlmostEqual(
                report["paired"][str(width)]["throughputRatio"],
                median(a / b for a, b in zip(before, after, strict=True)),
            )

    def test_order_recovery_parallel_mixed_clients(self):
        """Reject the per-lane control mislabeled as the shared-adapter cache study."""
        probe = PROBE.parent / "order-recovery"
        builds = order_recovery_parallel.cache_builds(probe)
        revision, _ = builds["candidate"]
        builds["candidate"] = (
            revision,
            order_recovery_parallel.overlays(probe, "candidate"),
        )
        with self.assertRaisesRegex(ValueError, "Changed native operation inputs"):
            order_recovery_parallel.compare_builds(
                probe, probe / "parallel/cache", builds
            )

    def test_order_recovery_parallel_loads(self):
        """Independently reconcile load phases and paired wall times across both placements."""
        probe = PROBE.parent / "order-recovery"
        folder = probe / "parallel" / "loads"
        report = order_recovery_parallel.replay(probe, study="loads")
        wall = {}
        for role, profiles in report["profiles"].items():
            raw = read_trials(folder / "profiles" / role, ("first",))["first"]
            timings = read_trials(folder / role)
            rejected = folder / role / "excluded"
            self.assertEqual(
                sorted(report["timings"][role]["excluded"]),
                sorted(p.name.removesuffix(".json.gz") for p in rejected.glob("*.json.gz")),
            )
            for width, counts in profiles.items():
                with self.subTest(role=role, width=width):
                    loads = [
                        call
                        for b in raw["batches"]
                        if b["width"] == int(width) and b["round"] >= 0
                        for lane in b["lanes"]
                        for row in lane
                        for call in row["calls"]
                        if call["kind"] == "load"
                    ]
                    self.assertEqual(counts["orders"], 72)
                    self.assertEqual(counts["calls"], len(loads))
                    self.assertEqual(sum(counts["paths"].values()), len(loads))
                    self.assertEqual(
                        counts["paths"]["other"],
                        sum("other" in c["phases"] for c in loads),
                    )
                    means = counts["msPerOrder"]
                    self.assertAlmostEqual(
                        means["load"], sum(c["elapsed"] for c in loads) / 72e6
                    )
                    self.assertAlmostEqual(
                        means["load"], sum(v for k, v in means.items() if k != "load")
                    )
                    wall[role, width] = [
                        b["elapsed"]
                        for trial in timings.values()
                        for b in trial["batches"]
                        if b["round"] >= 0 and b["width"] == int(width)
                    ]
        for width, values in report["paired"].items():
            ratios = [
                new / old
                for new, old in zip(
                    wall["candidate", width], wall["baseline", width], strict=True
                )
            ]
            self.assertEqual(len(ratios), 9)
            self.assertAlmostEqual(
                values["batchDuration"]["pairedRatio"], median(ratios)
            )

    def test_order_recovery_parallel_clock_corruption(self):
        """Reject switched clocks, impossible receipt reuse and times outside the wrapper."""
        folder = PROBE.parent / "order-recovery/parallel/loads/profiles/baseline"
        data = read_trials(folder, ("first",))["first"]
        call = next(
            c
            for b in data["batches"]
            for lane in b["lanes"]
            for row in lane
            for c in row["calls"]
            if c["kind"] == "load" and "history" in c["phases"]
        )
        check = order_recovery_parallel.load_path
        with self.assertRaisesRegex(ValueError, "non-load"):
            check(dict(call, kind="commit"))
        with self.assertRaisesRegex(ValueError, "intervals"):
            check(dict(call, elapsed=1))
        phases = {"other" if k == "same" else k: v for k, v in call["phases"].items()}
        with self.assertRaisesRegex(ValueError, "reconstruction path"):
            check(dict(call, phases=phases))

    def test_order_recovery_parallel(self):
        """Recalculate rates from elapsed batches and verify the workload stays balanced."""
        probe = PROBE.parent / "order-recovery"
        report = order_recovery_parallel.replay(probe)
        trials = read_trials(probe / "parallel")
        for width in (1, 4, 8):
            with self.subTest(width=width):
                batches = [
                    batch
                    for trial in trials.values()
                    for batch in trial["batches"]
                    if batch["round"] >= 0 and batch["width"] == width
                ]
                self.assertEqual(len(batches), 9)
                for batch in batches:
                    outcomes = Counter(
                        row["order"].split("-")[0]
                        for lane in batch["lanes"]
                        for row in lane
                    )
                    self.assertEqual(outcomes, {"clean": 8, "lost": 8, "retry": 8})
                values = report["widths"][str(width)]
                self.assertEqual(values["orders"], 216)
                self.assertAlmostEqual(
                    values["ordersPerSecond"], 216e9 / sum(b["elapsed"] for b in batches)
                )
                self.assertLessEqual(values["meanConcurrency"], width)
                times = sorted(
                    row["elapsed"]
                    for batch in batches
                    for lane in batch["lanes"]
                    for row in lane
                )
                self.assertEqual(values["p99Ms"], times[-3] / 1e6)
                affected = sum(
                    any(c["elapsed"] >= 50_000_000 for c in row["calls"])
                    for b in batches
                    for lane in b["lanes"]
                    for row in lane
                )
                self.assertEqual(values["ordersWithLongCalls"], affected)

    def test_order_recovery_parallel_corruption(self):
        """Reject serial execution mislabeled as parallel and cross-order evidence."""
        folder = PROBE.parent / "order-recovery" / "parallel"
        data = read_trials(folder, ("first",))["first"]
        batch = next(
            b for b in data["batches"] if b["width"] == 8 and b["round"] == 0
        )
        lane = batch["lanes"][0]
        check = order_recovery_parallel.checked_batches
        lane[0], lane[1] = lane[1], lane[0]
        with self.assertRaisesRegex(ValueError, "service history"):
            check(data, 0)
        lane[0], lane[1] = lane[1], lane[0]
        duration = batch["elapsed"]
        batch["elapsed"] = 1
        with self.assertRaisesRegex(ValueError, "outside measured batch"):
            check(data, 0)
        batch["elapsed"] = duration
        begin = batch["start"]
        for sequence in batch["lanes"]:
            for row in sequence:
                row["begin"] = begin
                begin += row["elapsed"]
        batch["elapsed"] = begin - batch["start"]
        with self.assertRaisesRegex(ValueError, "did not run concurrently"):
            check(data, 0)

    def test_order_recovery_storage_exclusions(self):
        """Recheck each excluded attempt against CPU limits and accepted hashes."""
        root = PROBE.parent / "order-recovery" / "storage"
        for study, count in (("phases", 1), ("before", 1), ("allocation-baseline", 2)):
            self.check_excluded_files(root / study, ".", count)

    def test_order_recovery_storage_comparison(self):
        """Replay both SDKs including crash recovery and keep allocation claims separated."""
        probe = PROBE.parent / "order-recovery"
        for study in (
            "before",
            "after",
            "allocation-baseline",
            "allocations",
            "validated",
            "validated-allocations",
            "persisted",
            "persisted-allocations",
            "restored",
            "restored-allocations",
        ):
            with self.subTest(study=study):
                report = order_recovery_storage.replay(probe, study)
                self.assertEqual(report["restarts"], 3)
                for case in report["cases"].values():
                    for arm in ("postgres", "memory"):
                        self.assertEqual(case[arm]["orders"], 36)
                        self.assertEqual(
                            "bytes" in case[arm]["medians"],
                            study
                            in (
                                "allocation-baseline",
                                "allocations",
                                "validated-allocations",
                                "persisted-allocations",
                                "restored-allocations",
                            ),
                        )

    def test_order_recovery_validation_exclusions(self):
        """Confirm both rejected allocation attempts exceeded the host CPU gate."""
        folder = PROBE.parent / "order-recovery" / "storage" / "validated-allocations"
        self.check_excluded_files(folder, ".", 2)

    def test_order_recovery_page_exclusions(self):
        """Check the rejected compression trial against the original quiet-host limits."""
        folder = PROBE.parent / "order-recovery" / "storage" / "toast"
        self.check_excluded_files(folder, ".", 1)

    def test_order_recovery_wal_diagnostics(self):
        """Reconcile all measured writes and keep noisy runs outside the qualifying sample."""
        probe = PROBE.parent / "order-recovery"
        results = {
            name: order_recovery_storage.replay(probe, name)
            for name in ("wal-parent", "wal-candidate")
        }
        for name, report in results.items():
            with self.subTest(name=name):
                self.assertEqual(report["kinds"]["initialize"], 36)
                self.assertEqual(report["kinds"]["acquire"], 36)
                self.assertEqual(report["writes"], sum(report["kinds"].values()))
                self.assertGreater(report["syncs"], 0)
        candidate = results["wal-candidate"]
        noisy = candidate["excludedDiagnostics"]["first-0"]
        # Verify the actual slow events from the rejected attempt. The latency
        # comparison above always uses the accepted archive and its own denominator.
        self.assertEqual(len(noisy["slow"]), 8)
        self.assertEqual({p["syncs"] for p in noisy["slow"]}, {1})
        self.assertTrue(all(p["syncMs"] > p["commitMs"] * 0.99 for p in noisy["slow"]))
        folder = probe / "storage" / "wal-candidate"
        trial = read_trials(folder / "excluded", ("first-0",))["first-0"]
        with self.assertRaisesRegex(ValueError, "Competing physical host activity"):
            order_recovery.batches(trial, 0, allocations=False)

    def test_order_recovery_wal_exclusion(self):
        """Reject tampered raw attempts and prevent accepted trials reappearing as noisy."""
        folder = PROBE.parent / "order-recovery" / "storage" / "wal-candidate"
        with TemporaryDirectory() as temp:
            copy = Path(temp) / "candidate"
            shutil.copytree(folder, copy)
            reference = read_trials(copy, ("first",))["first"]
            excluded = read_json(copy / "excluded.json")
            record = excluded["first-0"]
            accepted = read_json(copy / "inputs.json")["trials"]["first.json.gz"]
            for digest in ("0" * 64, accepted):
                if digest == accepted:
                    shutil.copyfile(copy / "first.json.gz", copy / "excluded/first-0.json.gz")
                record["sha256"] = digest
                dump(copy / "excluded.json", excluded)
                with self.assertRaisesRegex(ValueError, "Changed or reused"):
                    list(order_recovery.excluded_trials(copy, reference))

    def test_order_recovery_wal_corruption(self):
        """Reject relaxed durability, invalid timers and counter resets."""
        folder = PROBE.parent / "order-recovery" / "storage" / "wal-candidate"
        trial = read_trials(folder, ("first",))["first"]
        writes = [
            c
            for b in trial["batches"]
            for r in b["rows"]
            for c in r["calls"]
            if c["write"]
        ]
        call = writes[1]
        check = order_recovery_storage.checked_write
        for key in ("timing", "fsync", "synchronous", "method"):
            with (
                self.subTest(key=key),
                self.assertRaisesRegex(ValueError, "WAL policy"),
            ):
                check(dict(call, write={**call["write"], key: "off"}), "postgres")
        with self.assertRaisesRegex(ValueError, "counter or interval"):
            check(dict(call, elapsed=0), "postgres")
        with self.assertRaisesRegex(ValueError, "counter or interval"):
            check(
                dict(call, write=dict(call["write"], syncMs=float("nan"))), "postgres"
            )
        call["write"]["syncs"] = 0
        with self.assertRaisesRegex(ValueError, "Backwards WAL counter"):
            list(order_recovery_storage.write_samples(trial))

    def test_order_recovery_stall_repeat(self):
        """Keep all original timed stalls and independently count the fresh call populations."""
        probe = PROBE.parent / "order-recovery"
        report = order_recovery_storage.replay(probe, "stalls")
        original = report["archives"]["initial"]["candidate"]
        slow = [event for trial in original.values() for event in trial["slow"]]
        self.assertEqual(len(slow), 18)
        self.assertEqual(
            {event["kind"] for event in slow}, {"initialize", "commit", "renew"}
        )
        parent = report["reports"]["baseline"]["intervals"]["second"]
        self.assertEqual(len(parent["slow"]), 13)
        self.assertGreater(parent["calls"]["postgres"]["renew"]["maxNs"], 2_000_000_000)
        for role, arm in report["reports"].items():
            for name, trial in arm["intervals"].items():
                with self.subTest(role=role, name=name):
                    folder = probe / "storage" / "stalls" / role
                    raw = read_trials(folder, (name,))[name]
                    expected = [
                        c["elapsed"]
                        for b in raw["batches"]
                        if b["round"] >= 0
                        for row in b["rows"]
                        for c in row["calls"]
                        if c["elapsed"] >= 50_000_000
                    ]
                    self.assertEqual([v["elapsedNs"] for v in trial["slow"]], expected)
                    self.assertEqual(trial["calls"]["postgres"]["commit"]["count"], 756)
                    self.assertEqual(trial["calls"]["postgres"]["renew"]["count"], 504)

    def test_order_recovery_load_exclusions(self):
        """Require competing host activity and a distinct digest for both rejected attempts."""
        root = PROBE.parent / "order-recovery" / "storage"
        for study in ("loads", "restored"):
            self.check_excluded_files(root / study, ".", 1)

    def test_order_recovery_alternating(self):
        """Independently pair each trial and round of the rotating fresh database runs."""
        probe = PROBE.parent / "order-recovery"
        report = order_recovery_storage.replay(probe, "alternating")
        runs = report["reports"]
        order = sorted(
            (window["start"], role)
            for role, result in runs.items()
            for window in result["windows"].values()
        )
        self.assertEqual(
            [role for _, role in order],
            ["baseline", "candidate", "candidate", "baseline", "baseline", "candidate"],
        )
        for case, arms in report["cases"].items():
            left = runs["baseline"]["cases"][case]["postgres"]["batches"]
            right = runs["candidate"]["cases"][case]["postgres"]["batches"]
            for key in ("elapsedMs", "loadMs", "commitMs", "renewMs"):
                ratios = [right[key][i] / left[key][i] for i in range(9)]
                paired = arms["postgres"][key]
                self.assertEqual(paired["pairs"], 9)
                self.assertEqual(paired["pairedRatio"], sorted(ratios)[4])
                self.assertEqual(paired["faster"], sum(value < 1 for value in ratios))

    def test_order_recovery_load_profiles(self):
        """Account for each standalone load and every other call that read the same root."""
        probe = PROBE.parent / "order-recovery"
        for study in ("loads", "loads-repeat"):
            with self.subTest(study=study):
                report = order_recovery_storage.replay(probe, study)
                for groups in report["cases"].values():
                    self.assertEqual(groups["load"]["orders"], 12)
                    loads = groups["load"]["means"]
                    self.assertAlmostEqual(
                        loads["reuse"] + loads["miss"], loads["calls"]
                    )
                    self.assertGreater(loads["decodeNs"], 0)
                    self.assertGreater(loads["verifyEncodingNs"], 0)
                    if study == "loads-repeat":
                        self.assertGreater(loads["history"], 0)
                        self.assertLessEqual(loads["history"], loads["miss"])
                    else:
                        self.assertNotIn("history", loads)

    def test_order_recovery_load_phase_integrity(self):
        """Reject incomplete verification, impossible timing and reuse on the parent."""
        folder = PROBE.parent / "order-recovery" / "storage" / "loads-repeat"
        data = read_trials(folder, ("first",))["first"]
        call = next(
            call
            for batch in data["batches"]
            for row in batch["rows"]
            for call in row["calls"]
            if call["kind"] == "load"
            and any(p["name"] == "history" for p in call["phases"])
        )
        check = order_recovery_storage.checked_load
        with self.assertRaisesRegex(ValueError, "reconstruction phase sequence"):
            check(call, "postgres", history=False)
        phases = call["phases"]
        for name in ("verifyPages", "decode", "verifyEncoding", "restore"):
            with (
                self.subTest(omitted=name),
                self.assertRaisesRegex(ValueError, "reconstruction phase sequence"),
            ):
                check(
                    dict(call, phases=[p for p in phases if p["name"] != name]),
                    "postgres",
                    history=True,
                )
        with self.assertRaisesRegex(ValueError, "phase interval"):
            check(dict(call, elapsed=0), "postgres", history=True)

    def test_order_recovery_page_controls(self):
        """Verify exact dispatch and row reconciliation on the baseline and both table policies."""
        probe = PROBE.parent / "order-recovery"
        for name in ("pages", "toast", "anchors", "pages-repeat", "existing"):
            with self.subTest(name=name):
                report = order_recovery_storage.replay(probe, name)
                for case in report["cases"].values():
                    self.assertEqual(case["orders"], 12)
                    means = case["means"]
                    self.assertGreater(means["insertExecuteMs"], 0)
                    if name in ("pages-repeat", "existing"):
                        self.assertLess(means["submissions"], means["missing"])
                    else:
                        self.assertEqual(means["submissions"], means["missing"])

    def test_order_recovery_page_corruption(self):
        """Reject lost statements, malformed page accounting or disabled controls."""
        probe = PROBE.parent / "order-recovery"
        folder = probe / "storage" / "pages"
        data = read_trials(folder, ("first",))["first"]
        row = data["restart"]
        check = order_recovery_storage.checked_pages
        statement = next(
            s for s in row["pageStatements"] if s["sql"].startswith("INSERT")
        )
        statement["rows"] -= 1
        with self.assertRaisesRegex(ValueError, "counts disagree"):
            check(row, "postgres", batch_limit=1)
        statement["rows"] += 1
        original = statement["executeMs"]
        statement["executeMs"] = float("nan")
        with self.assertRaisesRegex(ValueError, "statement metric"):
            check(row, "postgres", batch_limit=1)
        statement["executeMs"] = original
        call = next(c for c in row["calls"] if c["pages"] and c["kind"] == "commit")
        lookup = call["pages"].pop("lookup")
        with self.assertRaisesRegex(ValueError, "page counter"):
            check(row, "postgres", batch_limit=1)
        call["pages"]["lookup"] = lookup
        for key in ("bytes", "submissions", "total"):
            with self.subTest(metric=key):
                original = call["pages"][key]
                call["pages"][key] = 0
                with self.assertRaisesRegex(ValueError, "Inconsistent page"):
                    check(row, "postgres", batch_limit=1)
                call["pages"][key] = original
        with self.assertRaisesRegex(ValueError, "server arguments"):
            order_recovery_storage.diagnostic_trial(probe, folder, "toast")

    def test_order_recovery_commit_phases(self):
        """Require both providers and full commit histories on every diagnostic rotation."""
        probe = PROBE.parent / "order-recovery"
        for study in ("commits", "commit-repeat"):
            report = order_recovery_storage.replay(probe, study)
            for case in report["cases"].values():
                self.assertEqual(case["postgres"]["orders"], 12)
                self.assertEqual(case["memory"]["orders"], 12)
                pg = case["postgres"]["means"]
                memory = case["memory"]["means"]
                self.assertEqual(pg["commits"], memory["commits"])
                self.assertGreater(pg["writePagesNs"], 0)
                self.assertNotIn("writePagesNs", memory)
                for means in (pg, memory):
                    self.assertGreater(means["receiptBytes"], 0)
                    self.assertGreater(means["emissionsNs"], 0)
                    self.assertGreater(means["durableOperationsNs"], 0)

    def test_order_recovery_corrupt_commit(self):
        """Reject skipped validation, missing receipts and invalid attribution."""
        folder = PROBE.parent / "order-recovery" / "storage" / "commits"
        trial = read_trials(folder, ("first",))["first"]
        call = next(c for c in trial["restart"]["calls"] if c["kind"] == "commit")
        check = order_recovery_storage.checked_commit
        for name in ("emissions", "durableOperations", "receipt", "writePages"):
            phases = [p for p in call["phases"] if p["name"] != name]
            with self.assertRaisesRegex(ValueError, "commit phase sequence"):
                check(dict(call, phases=phases), "postgres")
        with self.assertRaisesRegex(ValueError, "commit phase sequence"):
            check(call, "memory")
        with self.assertRaisesRegex(ValueError, "phase interval"):
            check(dict(call, allocated=0), "postgres")

    def test_order_recovery_checkpoint_phases(self):
        """Check phase coverage and reject damaged timelines even with a valid wrapper."""
        probe = PROBE.parent / "order-recovery"
        report = order_recovery_storage.replay(probe, "phases")
        case = report["cases"]["clean"]
        self.assertEqual(case["orders"], 12)
        self.assertLess(case["means"]["repeatReads"], case["means"]["calls"])
        self.assertGreater(case["means"]["unchangedPagingNs"], 0)
        trial = read_trials(probe / "storage" / "phases", ("first",))["first"]
        call = next(c for c in trial["restart"]["calls"] if c["kind"] == "load")
        check = order_recovery_storage.checked_phases
        with self.assertRaisesRegex(ValueError, "memory control"):
            check(call, "memory")
        with self.assertRaisesRegex(ValueError, "phase sequence"):
            check(dict(call, phases=call["phases"][::-1]), "postgres")
        for metric in ("elapsed", "allocated"):
            with self.assertRaisesRegex(ValueError, "phase interval"):
                check({**call, metric: 0}, "postgres")

    def test_order_recovery_replay(self):
        """Require both providers and every recovery scenario in each paired rotation."""
        result = order_recovery.replay(PROBE.parent / "order-recovery", "workstation")
        self.check_excluded_files(PROBE.parent / "order-recovery", "workstation", 3)
        self.assertEqual(result["restarts"], 3)
        self.assertEqual(set(result["cases"]), {"clean", "retry", "lost"})
        for case in result["cases"].values():
            for arm in ("postgres", "memory"):
                self.assertEqual(case[arm]["orders"], 36)
            for metric in ("elapsedMs", "bytes"):
                ratios = [
                    a / b
                    for a, b in zip(
                        case["postgres"]["batches"][metric],
                        case["memory"]["batches"][metric],
                        strict=True,
                    )
                ]
                self.assertEqual(len(ratios), 9)
                self.assertEqual(
                    case["postgresVsMemory"][metric]["pairedRatio"], median(ratios)
                )

    def test_order_recovery_counter_regression(self):
        """Identify negative intervals without selectively keeping the remaining orders."""
        probe = PROBE.parent / "order-recovery"
        failures = order_recovery.replay(probe, "precise")["counterFailures"]
        repeat = order_recovery.replay(probe, "approximate")
        self.assertNotIn("bytes", repeat["cases"]["clean"]["postgres"]["medians"])
        self.assertTrue(any(repeat["counterFailures"].values()))
        self.assertIn("clean-postgres-0-0", failures["first"])
        trial = read_trials(probe / "precise", ("first",))["first"]
        with self.assertRaisesRegex(ValueError, "Invalid duration or allocation"):
            order_recovery.batches(trial, 0)

    def test_order_recovery_bad_evidence(self):
        """Reject redelivery, a missing retry, an omitted receipt or double counted time."""
        data = read_trials(PROBE.parent / "order-recovery/workstation", ("first",))[
            "first"
        ]
        restart = data["restart"]
        history = data["history"]
        with self.assertRaisesRegex(ValueError, "service history"):
            order_recovery.checked_order(
                restart,
                "restart",
                "restart",
                {"restart": [*history["restart"], "authorize"]},
                True,
            )
        for mutation in (
            {"replies": 2},
            {"reconciliations": 0},
            {"http": restart["elapsed"]},
            {"calls": []},
        ):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                order_recovery.checked_order(
                    restart | mutation, "restart", "restart", history, True
                )
        batch = next(b for b in data["batches"] if b["scenario"] == "retry")
        batch["rows"][0]["attempts"] = 1
        with self.assertRaisesRegex(ValueError, "Incorrect durable outcome"):
            order_recovery.batches(data, 0)

    def test_batching_comparison(self):
        """Recompute both trace schedules and check that each comparison uses every round."""
        reports = order_batching.replay(PROBE)
        self.assertEqual(sum(report["orders"] for report in reports.values()), 110592)
        for report in reports.values():
            for case in report["cases"].values():
                for metrics in case["sdkOver"].values():
                    self.assertEqual(metrics["cpuUs"]["pairs"], 36)
                    self.assertEqual(len(metrics["ordersPerSecond"]["trialRatios"]), 3)

    def test_first_trace_access(self):
        """Replay both profiles and require a full set of comparisons after the timer."""
        baseline = order_batching.replay(PROBE, order_batching.TRACE_STAGES)["profile"]
        self.assertEqual(baseline["orders"], 4608)
        report = order_batching.replay(PROBE, order_batching.TRACE_PAIR)["profile"]
        self.assertEqual(report["verifiedEvents"], 147456)
        for effect in report["directOverExpanded"].values():
            self.assertEqual(effect["pairs"], 36)
            self.assertEqual(len(effect["trialRatios"]), 3)

    def test_trace_first_access_rejects_incomplete_profiles(self):
        """Catch lost traces and unbalanced first reads even if total calls still match."""
        study = order_batching.TRACE_PAIR
        trials = read_trials(PROBE / study.folder / "profile")
        row = trials["first"]["samples"][0]
        row["verified"] -= 1
        with self.assertRaisesRegex(ValueError, "event comparison"):
            order_batching.traversal_report(trials, study)
        row["verified"] += 1
        row["direct"]["Calls"] -= 1
        row["expanded"]["Calls"] += 1
        with self.assertRaisesRegex(ValueError, "operation count"):
            order_batching.traversal_report(trials, study)

    def test_trace_view_keeps_histories_and_commands(self):
        """Compare each trace-view trial to the published prepared decoder on the same inputs."""
        self.check_evidence_rerun(order_batching.TRACE_VIEW, "decode")

    def test_decode_profiles(self):
        """Check the two replay paths and every matched decoder pair."""
        for study in (order_batching.DECODE_BASE, order_batching.DECODE_PAIR):
            result = order_batching.replay(PROBE, study)["profile"]
            self.assertEqual(result["orders"], 384)
            self.assertEqual(result["decodesPerReaderPerPass"], 73728)
        for metric in result["preparedOverJson"].values():
            self.assertEqual(metric["pairs"], 36)
            self.assertEqual(len(metric["trialRatios"]), 3)

    def test_decoder_rejects_incomplete_reads(self):
        """Reject missing operations, overlapping stages, and a missing reference pass."""
        study = order_batching.DECODE_PAIR
        trials = read_trials(PROBE / study.folder / "profile")
        sample = trials["first"]["profile"][0]
        blocks = sample["blocks"]
        for key, changed in (
            ("Lookup", {"Calls": 5 * 2048}),
            ("Scalar", {"Calls": 0}),
            ("Order", {"Ticks": blocks["Total"]["Ticks"]}),
            ("Stock", {"Bytes": blocks["Total"]["Bytes"] + 1}),
        ):
            broken = {**blocks, key: {**blocks[key], **changed}}
            with self.subTest(key=key), self.assertRaises(ValueError):
                order_batching.decode_costs(sample["plain"], broken)
        del sample["legacy"]
        with self.assertRaisesRegex(ValueError, "decoder pair"):
            order_batching.decoder_report(trials, study)

    def test_prepared_reader_keeps_evidence_and_commands(self):
        """Verify all histories and SQL against the previous domain comparison."""
        self.check_evidence_rerun(order_batching.PREPARED_EVIDENCE, "ef-repeat")

    def check_evidence_rerun(self, study, previous):
        """Require unchanged statements, deterministic evidence and checked batch sizes."""
        reports = order_batching.replay(PROBE, study)
        self.assertEqual(sum(item["orders"] for item in reports.values()), 110592)
        for name in reports:
            original = read_trials(PROBE / previous / name)
            for trial, data in read_trials(PROBE / study.folder / name).items():
                self.assertEqual(data["examples"], original[trial]["examples"])
                self.assertEqual(data["commands"], original[trial]["commands"])
                self.assertEqual(sum(row["verified"] for row in data["samples"]), 9216)

    def test_unwritten_policies_preserve_attempts(self):
        """The commit and rollback arms must return identical checked histories for every attempt."""
        for study in (order_batching.ROLLBACK_FIXED, order_batching.ROLLBACK_ROTATED):
            report = order_batching.replay(PROBE, study)["validated"]
            self.assertEqual(report["attempts"], 41472)
            for case in report["cases"].values():
                self.assertEqual(
                    case["sdkOver"]["commit"]["ordersPerSecond"]["pairs"], 36
                )
                self.assertEqual(case["sdkOverCommit"]["Conflict"]["pairs"], 36)
                self.assertEqual(len(case["sdkOverCommit"]["Stale"]["trialRatios"]), 3)
            data = read_trials(PROBE / study.folder / "validated", ("first",))["first"]
            pair = next(order_batching.checked(data, 0, True, study))[1]
            arms = {row["arm"]: row for row in data["samples"][:4]}
            self.assertEqual(arms["sdk"]["records"], arms["commit"]["records"])
            for label in ("sdk", "commit"):
                conflicts = [
                    tick
                    for tick, outcome in zip(
                        arms[label]["ticks"], arms[label]["results"][:128], strict=True
                    )
                    if outcome == "Conflict"
                ]
                self.assertEqual(len(conflicts), 16)
                self.assertEqual(pair[label]["Conflict"], median(conflicts) / 1000)

    def test_unwritten_rejects_changed_control(self):
        """Do not score an altered SQL statement or a missing commit-arm retry record."""
        study = order_batching.ROLLBACK_ROTATED
        data = read_trials(PROBE / study.folder / "validated", ("first",))["first"]
        original = data["commands"]["commit"][0]
        data["commands"]["commit"][0] = "SELECT 1"
        with self.assertRaisesRegex(ValueError, "Changed SDK SQL"):
            next(order_batching.checked(data, 0, True, study))
        data["commands"]["commit"][0] = original
        control = next(row for row in data["samples"] if row["arm"] == "commit")
        control["records"].pop()
        with self.assertRaisesRegex(ValueError, "mixed placement records"):
            next(order_batching.checked(data, 0, True, study))

    def test_unwritten_success_and_ef_controls(self):
        """Preserve successful write evidence and both EF transaction-ending controls."""
        self.check_evidence_rerun(order_batching.ROLLBACK_SUCCESS, "traversal")
        report = order_batching.replay(PROBE, order_batching.ROLLBACK_END)["validated"]
        self.assertEqual(report["attempts"], 41472)
        for case in report["cases"].values():
            for effect in ("efCommitOverRollback", "sdkOverEfCommit"):
                self.assertEqual(case[effect]["Conflict"]["pairs"], 36)

    def test_two_item_orders(self):
        """Replay every round and reconcile deadlock victims with whole-order attempts."""
        report = order_batching.replay(PROBE, order_batching.MULTI)["validated"]
        self.assertEqual(report["orders"], 41472)
        for case in ("disjoint", "ordered"):
            self.assertFalse(any(report["cases"][case]["deadlocks"].values()))
        victims = report["cases"]["opposed"]["deadlocks"]
        self.assertTrue(all(0 < count <= 2304 for count in victims.values()))
        self.assertEqual(report["attempts"], report["orders"] + sum(victims.values()))
        for arm in victims:
            self.assertEqual(report["orderedOverOpposed"][arm]["p99Us"]["pairs"], 36)

    def test_reject_inconsistent_forced_deadlock(self):
        """A victim must leave no row before the retry and reacquire in canonical order."""
        data = read_trials(PROBE / "multi/validated", ("first",))["first"]
        check = data["checks"]["sdk"]
        order_multi.preflight(check)
        for change in (
            {"beforeRetry": check["victim"]},
            {"retryLocks": ["sku1", "sku0"]},
            {"held": ["sku0", "sku0"]},
            {"afterRetry": [1]},
            {"states": ["40P01", "40P01"]},
            {"insufficientRolledBack": False},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                order_multi.preflight(check | change)

    def test_reject_impossible_two_item_schedule(self):
        """Reject order drift, double victims, missing retries and other SQL errors."""
        data = read_trials(PROBE / "multi/validated", ("first",))["first"]
        row = next(r for r in data["samples"] if r["scenario"] == "opposed")
        for change in (
            {"first": row["second"]},
            {"states": ["40001", *row["states"][1:]]},
            {
                "states": ["40P01", *row["states"][1:]],
                "retries": [0, *row["retries"][1:]],
            },
            {
                "states": ["40P01", "40P01", *row["states"][2:]],
                "retries": [1, 1, *row["retries"][2:]],
            },
            {"verified": 127},
        ):
            with self.subTest(field=next(iter(change))), self.assertRaises(ValueError):
                order_multi.check_batch(
                    row | change, ("opposed", 8, 4), 0, row["round"], data["frequency"]
                )

    def test_overlap_lock_sequences(self):
        """Check both lock orders and reject missing lane isolation or partial orders."""
        study = order_batching.OVERLAP
        folder = PROBE / study.folder / "validated"
        data = read_trials(folder, ("first",))["first"]
        for case, common in (("hot-first", "first"), ("hot-last", "second")):
            row = next(
                r
                for r in data["samples"]
                if r["scenario"] == case and r["arm"] == "sdk"
            )
            private = "second" if common == "first" else "first"
            self.assertEqual(row[common], ["sku0"] * 128)
            self.assertEqual(row[private], [f"sku{i + 1}" for i in range(8)] * 16)
            for change in (
                {common: row[private], private: row[common]},
                {private: ["sku1"] * 128},
                {"verified": 127},
                {"states": ["40P01"] + [None] * 127},
            ):
                with (
                    self.subTest(case=case, field=next(iter(change))),
                    self.assertRaises(ValueError),
                ):
                    order_multi.check_batch(
                        row | change,
                        (case, 8, 8),
                        0,
                        row["round"],
                        data["frequency"],
                        bounded=True,
                    )
        check = data["checks"]["sdk"]
        for change in (
            {"sharedLocks": list(reversed(check["sharedLocks"]))},
            {"winners": [0, 1, 2, 2]},
            {"winners": [0, 1, 2, 8]},
            {"privateLocks": ["sku1"] * 8},
        ):
            data["checks"]["sdk"] = check | change
            with (
                self.subTest(change=change),
                self.assertRaisesRegex(ValueError, "lock preflight"),
            ):
                list(order_batching.checked(data, 0, True, study))

    def test_scarcity_per_wave(self):
        """Check individual baskets and reject shifted winners even with the same total."""
        study = order_batching.SCARCITY
        data = read_trials(PROBE / study.folder / "validated", ("first",))["first"]
        row = next(
            r
            for r in data["samples"]
            if r["scenario"] == "limited-last" and r["arm"] == "sdk"
        )
        case = ("limited-last", 8, 4)
        result = order_multi.scarcity_metrics(row, case, data["frequency"])
        self.assertEqual(result["placed"], 64)
        self.assertEqual(result["attemptsPerSecond"], 2 * result["ordersPerSecond"])
        self.assertEqual(result["bytes"], row["allocated"] / 128)
        self.assertEqual(
            result["rejectedP50Us"],
            median(
                t for t, won in zip(row["ticks"], row["placed"], strict=True) if not won
            )
            / 1000,
        )
        self.assertEqual((row["first"][15], row["second"][15]), ("sku17", "sku9"))
        shifted = list(row["placed"])
        shifted[shifted.index(True)] = False
        shifted[shifted.index(False, 8)] = True
        self.assertEqual(sum(shifted), 64)
        for change in (
            {"placed": shifted},
            {"placed": [1, *row["placed"][1:]]},
            {"first": row["second"], "second": row["first"]},
            {"first": row["first"][:8] * 16},
            {"capacity": 8},
            {"verified": 64},
            {"ticks": row["ticks"][:-1]},
            {"retries": [1] * 128},
        ):
            with self.subTest(field=next(iter(change))), self.assertRaises(ValueError):
                order_multi.scarcity_metrics(row | change, case, data["frequency"])

    def test_scarcity_rotations(self):
        """Rebuild the paired lock-order effect using only elapsed times and verified stock."""
        ratios = []
        for study in (order_batching.SCARCITY, order_batching.SCARCITY_REVERSED):
            report = order_batching.replay(PROBE, study)["validated"]
            self.assertEqual(report["attempts"], 73728)
            folder = PROBE / study.folder / "validated"
            for data in read_trials(folder, study.trials).values():
                times = {
                    (row["round"], row["scenario"]): row["elapsed"]
                    for row in data["samples"]
                    if row["arm"] == "sdk"
                }
                ratios.extend(
                    times[i, "limited-first"] / times[i, "limited-last"]
                    for i in range(12)
                )
        combined = order_batching.scarcity_comparison(PROBE)
        self.assertEqual(combined, read_json(PROBE / "scarcity/combined.json"))
        self.assertEqual((combined["placed"], combined["rejected"]), (110592, 36864))
        effect = combined["lastOverFirst"]["limited"]["sdk"]["ordersPerSecond"]
        self.assertEqual(effect["pairs"], 72)
        self.assertAlmostEqual(effect["ratio"], median(ratios))

    def test_preview_profiles(self):
        """Reconstruct discarded speculative work from raw attempts and reject impossible marks."""
        for study in (order_batching.SPEC_INITIAL, order_batching.SPEC_PROFILE):
            report = order_batching.replay(PROBE, study)["validated"]
            folder = PROBE / study.folder / "validated"
            samples = [
                row
                for data in read_trials(folder, study.trials).values()
                for row in data["samples"]
                if row["arm"] == "sdk" and row["scenario"] == "limited-last"
            ]
            rejected = [
                point["preview"]
                for row in samples
                for placed, point in zip(row["placed"], row["profile"], strict=True)
                if not placed
            ]
            stats = report["cases"]["limited-last"]["sdk"]
            self.assertEqual(
                stats["rejected"]["previews"], sum(x > 0 for x in rejected)
            )
            self.assertEqual(
                stats["discardedBytesPerAttempt"], sum(rejected) / (2 * len(rejected))
            )
            self.assertNotIn("medians", report["cases"]["limited-last"])
            self.assertEqual(stats["placed"]["evaluations"], 4 * len(rejected))
            row = next(r for r in samples if any(p["preview"] for p in r["profile"]))
            strategy = study.strategies["sdk"]
            index = next(i for i, p in enumerate(row["profile"]) if p["preview"])
            point = row["profile"][index]
            for change in (
                {"reused": 1 - point["reused"]},
                {"evaluations": 3},
                {"preview": point["preview"] + 1},
                {"arguments": True},
            ):
                records = row["profile"].copy()
                records[index] = point | change
                with self.assertRaises(ValueError):
                    order_multi.preview_points(row | {"profile": records}, strategy)
            with self.assertRaises(ValueError):
                order_multi.preview_points(row | {"profile": []}, strategy)
            with self.assertRaises(ValueError):
                order_multi.preview_points(row, "EF Core")

    def test_preview_comparisons(self):
        """Pair raw batches by trial and round, including the identical-build repeat runs."""
        for name, studies in order_batching.SPEC_COMPARISONS.items():
            control = "batched" if name == "matched" else "ef"
            throughput = []
            allocations = []
            for study in studies:
                folder = PROBE / study.folder / "validated"
                order_batching.replay(PROBE, study)
                for data in read_trials(folder, study.trials).values():
                    batches = {
                        (r["round"], r["arm"]): r
                        for r in data["samples"]
                        if r["scenario"] == "limited-last"
                    }
                    for i in range(data["rounds"]):
                        sdk = batches[i, "sdk"]
                        peer = batches[i, control]
                        throughput.append(peer["elapsed"] / sdk["elapsed"])
                        allocations.append(sdk["allocated"] / peer["allocated"])
            rows = order_batching.rotation_rows(PROBE, studies)
            report = order_batching.scarcity_summary(rows, studies[0])
            self.assertEqual(
                report, read_json(PROBE / order_batching.SPEC_ROOT / f"{name}.json")
            )
            paired = report["cases"]["limited-last"]["sdkOver"][control]
            self.assertEqual(paired["bytes"]["pairs"], len(allocations))
            self.assertAlmostEqual(paired["bytes"]["ratio"], median(allocations))
            self.assertAlmostEqual(
                paired["ordersPerSecond"]["ratio"], median(throughput)
            )

    def test_saturation_replay(self):
        """Recount completions, waiting submissions and pass flags from archived clocks."""
        self.check_sweep(
            order_batching.SATURATION,
            (8000, 12000, 16000, 20000, 25000, 32000, 48000, 64000),
        )

    def test_saturation_repeat(self):
        """Verify new timings and the original assembly fingerprints for the same grid."""
        self.check_sweep(
            order_batching.SATURATION_REPEAT,
            (8000, 12000, 16000, 20000, 25000, 32000, 48000, 64000),
        )

    def test_saturation_fine_replay(self):
        """Apply identical thresholds to the supplemental rates around the capacity boundary."""
        self.check_sweep(
            order_batching.SATURATION_FINE, (4000, 6000, 10000, 14000, 18000)
        )

    def test_saturation_isolated_replay(self):
        """Recheck all clocks and independently apply the 3/3 rule at each offered rate."""
        self.check_sustained(
            order_batching.ISOLATED, (8000, 14000, 20000, 25000, 32000)
        )

    def test_saturation_narrow_replay(self):
        """Independently verify the five narrower rates and physical host load."""
        self.check_quiet_sweep(order_batching.NARROW, (6000, 8000, 10000, 12000, 14000))

    def test_saturation_upper_replay(self):
        """Recheck the higher offered rates against the same host and backlog limits."""
        self.check_quiet_sweep(
            order_batching.UPPER, (16000, 18000, 20000, 22000, 24000)
        )

    def test_stockout_command_intervals(self):
        """Only include contention on the same confirmed key before the winner commits."""
        shared = {
            "beforeFirst": 1000,
            "first": 2000,
            "later": 4000,
            "commands": 3,
            "completion": 1000,
            "afterCompletion": 1000,
            "committed": True,
        }
        loss = shared | {"commands": 1, "committed": False, "first": 5000, "later": 0}
        row = {
            "keys": [["a", "b"], ["a", "c"], ["b", "d"]],
            "placed": [True, False, False],
            "orders": {
                "before": [0] * 3,
                "open": [10] * 3,
                "held": [10000, 9000, 9000],
            },
            "reads": {"durations": [1000]},
            "starts": [0, 1000, 1000],
            "commands": [shared, loss, loss],
        }
        result = order_pool.order_costs(row)
        self.assertEqual(result["overlapCalls"], 1)
        self.assertEqual(result["overlapUsPerMixedCall"], 1)
        self.assertEqual(result["rejected"]["usPerMixedCall"]["between"], 0.5)
        for change in (
            {"first": 7000},
            {"commands": 2},
            {"committed": True},
            {"completion": 0},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                order_pool.order_costs(
                    row | {"commands": [shared, loss | change, loss]}
                )

    def check_stockouts(self, study):
        """Reconcile each trial's command costs to the independently measured hold clocks."""
        report = order_batching.replay(PROBE, study)["validated"]
        self.assertEqual(report["reads"], 5_184_000)
        self.assertEqual(report["placed"] + report["rejected"], 576000)
        self.assertEqual(set(report["blocks"]), {"plain12", "trace12"})
        trace = report["blocks"]["trace12"]
        for arm in ("sdk", "ef", "csharp"):
            self.assertEqual(len(trace["connections"][arm]), 3)
            for profile in trace["connections"][arm]:
                stages = profile["orders"]
                self.assertLessEqual(
                    stages["overlapCalls"], profile["rejected"]["count"]
                )
                self.assertLessEqual(
                    stages["overlapUsPerMixedCall"],
                    stages["rejected"]["usPerMixedCall"]["first"],
                )
                for role in ("placed", "rejected"):
                    self.assertEqual(stages[role]["count"], profile[role]["count"])
                    costs = stages[role]["usPerMixedCall"]
                    self.assertAlmostEqual(
                        costs["held"], profile[role]["heldUsPerMixedCall"]
                    )
                    self.assertAlmostEqual(
                        sum(v for k, v in costs.items() if k != "held"), costs["held"]
                    )
        return report

    def test_stockout_base(self):
        """Replay the original twelve-connection transaction profile."""
        self.check_stockouts(order_batching.REJECTIONS)

    def test_grouped_tail_pairing(self):
        """Give each database one vote and cancel reciprocal order effects."""

        def block(left, right):
            """Build one matched p99 observation from two latencies."""
            return {"sdk": {"p99": left}, "csharp": {"p99": right}}

        tied = order_tail.paired([block(5, 10), block(20, 10)], "p99")
        self.assertEqual(tied["databaseRatios"], [1])
        self.assertEqual(tied["signTestTwoSided"], 1)
        # Pair the windows directly, even when one control is an outlier.
        windows = [block(1, 10), block(9, 8), block(10, 9), block(20, 100)]
        paired = order_tail.paired(windows, "p99")
        self.assertAlmostEqual(paired["pairedRatio"], median([0.1, 9 / 8, 10 / 9, 0.2]))
        self.assertEqual(paired["faster"], 2)
        unanimous = order_tail.paired([block(8, 10), block(9, 10)] * 6, "p99")
        self.assertEqual(unanimous["signTestTwoSided"], 2 / 64)

    def test_grouped_tail_burst(self):
        """Use the same slowest orders for launch and in-call time, including the last offset."""
        targets = [i * 1_000_000_000 for i in range(16) for _ in range(25)]
        targets[-1] = 16_000_000_001
        clocks = {"starts": targets.copy(), "targets": targets, "ticks": [1000] * 400}
        row = {
            **clocks,
            "placed": [True, False] * 200,
            "commands": None,
            "pauseNs": 0,
            "elapsed": 17_000_000_000,
            "reads": clocks,
            "starts": targets.copy(),
            "ticks": [1000] * 400,
        }
        row["starts"][-1] += 12000
        row["ticks"][-4:-1] = [9000] * 3
        result = order_tail.details(row)
        self.assertEqual(result["slowestBySecond"], [0] * 15 + [4])
        self.assertEqual(result["slowestMeanLaunchUs"], 3)
        self.assertEqual(result["slowestMeanCallUs"], 7)
        self.assertEqual(result["typicalSecondUs"], 1)
        self.assertEqual(result["orderSecondsUs"][-1], 13)
        for change in (
            {"commands": []},
            {"pauseNs": -1},
            {"pauseNs": row["elapsed"] + 1},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                order_tail.details(row | change)

    def test_grouped_tail_replay(self):
        """Reconstruct balance, matched p99 ratios and tail counts from every qualifying pair."""
        report = order_batching.replay(PROBE, order_batching.GROUPED_TAIL)["validated"]
        windows = report["windows"]
        self.assertEqual(len(windows), 12)
        self.assertEqual(len(report["resources"]), 6)
        self.assertEqual(len({tuple(w["order"]) for w in windows[::2]}), 6)
        for first, second in zip(windows[::2], windows[1::2], strict=True):
            self.assertEqual(first["database"], second["database"])
            self.assertEqual(first["order"], second["order"][::-1])
        for arm in ("sdk", "ef", "csharp"):
            totals = report["arms"][arm]
            self.assertEqual(totals["reads"], 12 * 288000)
            self.assertEqual(totals["placed"] + totals["rejected"], 12 * 32000)
            for window in windows:
                sample = window[arm]
                self.assertEqual(sum(sample["slowestBySecond"]), 320)
                self.assertEqual(len(sample["readSecondsUs"]), 16)
                self.assertEqual(
                    sample["typicalSecondUs"], median(sample["orderSecondsUs"])
                )
                self.assertGreaterEqual(
                    sample["slowestMeanLaunchUs"] + sample["slowestMeanCallUs"],
                    sample["p99ScheduledUs"],
                )
        for key, summary in report["sdkVsNpgsql"].items():
            ratios = [w["sdk"][key] / w["csharp"][key] for w in windows]
            self.assertEqual(summary["faster"], sum(x < 1 for x in ratios))
            self.assertAlmostEqual(summary["pairedRatio"], median(ratios))
            for i, ratio in enumerate(summary["databaseRatios"]):
                self.assertAlmostEqual(ratio**2, ratios[2 * i] * ratios[2 * i + 1])

    def test_grouped_warm_replay(self):
        """Verify the longer warmup uses the exact first-pass permutations and request volume."""
        report = order_batching.replay(PROBE, order_batching.GROUPED_WARM)["validated"]
        prior = read_json(
            PROBE / order_batching.GROUPED_TAIL.folder / "validated/summary.json"
        )
        self.assertEqual(report["sdk"], prior["sdk"])
        self.assertEqual(report["ordersPerWarmup"], 8192)
        self.assertEqual(prior["ordersPerWarmup"], 128)
        self.assertEqual(len(report["windows"]), 6)
        for warm, cold in zip(report["windows"], prior["windows"][::2], strict=True):
            self.assertEqual(
                (warm["database"], warm["order"]), (cold["database"], cold["order"])
            )
            for arm in warm["order"]:
                r = warm[arm]
                self.assertEqual(r["placed"] + r["rejected"], 32000)
                self.assertEqual(r["reads"], 288000)
                self.assertEqual(sum(r["slowestBySecond"]), 320)
        for key, summary in report["sdkVsNpgsql"].items():
            ratios = [w["sdk"][key] / w["csharp"][key] for w in report["windows"]]
            self.assertEqual(ratios, summary["databaseRatios"])
            self.assertEqual(summary["faster"], sum(x < 1 for x in ratios))

    def test_grouped_tail_exclusions(self):
        """Check physical CPU exclusions independently of the measured latency."""
        self.check_exclusions(order_batching.GROUPED_TAIL, 3)

    def test_stockout_grouped(self):
        """Confirm the saved round trips without changing the number of writes or commits."""
        report = self.check_stockouts(order_batching.GROUPED)
        for block in report["blocks"].values():
            for width, case in block["wire"].items():
                self.assertEqual(case["sdk"]["roundTrips"], 4 if width == "2" else 5)
                self.assertEqual(case["csharp"]["roundTrips"], int(width) + 2)
                self.assertEqual(case["sdk"]["writeTrips"], 1)

    def test_pool_pressure_accounting(self):
        """Separate connection use from waiting and charge each role to the whole mix."""
        row = {
            "elapsed": 12000,
            "keys": [["a", "b"], ["b"]],
            "placed": [True, False],
            "orders": {
                "before": [100, 100],
                "open": [500, 500],
                "held": [6000, 2000],
                "close": [300, 300],
            },
            "stocks": {
                "before": [100, 100],
                "open": [1500, 1500],
                "held": [1000, 3000],
                "close": [100, 100],
            },
            "ticks": [7000, 3000],
            "reads": {"durations": [3000, 5000]},
        }
        profile = order_pool.costs(row, 2)
        self.assertEqual(profile["averageHeldConnections"], 1)
        self.assertEqual(profile["heldUsPerCall"], 3)
        self.assertEqual(profile["openUsPerCall"], 1)
        self.assertEqual(profile["placed"]["heldShare"], 0.5)
        self.assertEqual(profile["orderWidths"]["2-placed"]["heldUsPerMixedCall"], 1.5)
        self.assertEqual(profile["rejected"]["meanUs"]["after"], 0.1)
        self.assertEqual(profile["read"]["heldP99Us"], 3)
        self.assertEqual(profile["read"]["meanUs"]["after"], 0.3)
        with self.assertRaisesRegex(ValueError, "occupancy"):
            order_pool.costs(row | {"elapsed": 11000}, 1)

    def test_pool_pressure_clocks(self):
        """Reject missing, malformed or overlapping stage budgets and mislabeled controls."""
        good = {"before": [1], "open": [2], "held": [3], "close": [4]}
        for change in (
            {"held": [0]},
            {"open": []},
            {"close": [5]},
            {"before": [-1]},
            {"open": [True]},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                list(order_pool.checked_intervals(good | change, [10]))
        block = {
            "traced": False,
            "pool": 8,
            "samples": [{"orders": None, "stocks": good}],
        }
        with self.assertRaisesRegex(ValueError, "logging"):
            order_pool.verify_block(block, "plain8")
        for expected in ("trace8", "plain12"):
            with self.assertRaisesRegex(ValueError, "rotation"):
                order_pool.verify_block(block, expected)

    def test_pool_pressure_replay(self):
        """Recompute paired effects and reconcile all five stages to native durations."""
        report = order_batching.replay(PROBE, order_batching.PRESSURE)["validated"]
        self.assertEqual(report["reads"], 10_368_000)
        self.assertEqual(report["placed"] + report["rejected"], 1_152_000)
        self.assertEqual(len(report["resources"]), 3)
        blocks = report["blocks"]
        for arm in ("sdk", "ef", "csharp"):
            for effect, numerator, denominator in (
                ("plain12Over8", "plain12", "plain8"),
                ("trace12Over8", "trace12", "trace8"),
                ("traceOverPlain8", "trace8", "plain8"),
                ("traceOverPlain12", "trace12", "plain12"),
            ):
                paired = zip(
                    blocks[numerator]["cases"]["20000"][arm]["runs"],
                    blocks[denominator]["cases"]["20000"][arm]["runs"],
                    strict=True,
                )
                self.assertAlmostEqual(
                    report["throughputRatios"][arm][effect],
                    median(
                        a["windowCompletions"] / b["windowCompletions"]
                        for a, b in paired
                    ),
                )
            for pool in (8, 12):
                self.assertNotIn("connections", blocks[f"plain{pool}"])
                block = blocks[f"trace{pool}"]
                profiles = block["connections"][arm]
                self.assertEqual(len(profiles), 3)
                for cost, latency, run in zip(
                    profiles,
                    block["latencyUs"][arm],
                    block["cases"]["20000"][arm]["runs"],
                    strict=True,
                ):
                    roles = [cost[k] for k in ("read", "placed", "rejected")]
                    self.assertEqual(cost["read"]["count"], 288000)
                    self.assertEqual(cost["placed"]["count"], run["placed"])
                    self.assertEqual(sum(r["count"] for r in roles), 320000)
                    self.assertLessEqual(cost["averageHeldConnections"], pool)
                    self.assertAlmostEqual(sum(r["heldShare"] for r in roles), 1)
                    self.assertAlmostEqual(
                        sum(r["heldUsPerMixedCall"] for r in roles),
                        cost["heldUsPerCall"],
                    )
                    self.assertAlmostEqual(
                        sum(r["count"] * sum(r["meanUs"].values()) for r in roles)
                        / 320000,
                        latency["meanCall"],
                    )

    def test_saturation_upper_exclusions(self):
        """Verify that every omitted attempt failed the physical CPU check alone."""
        self.check_exclusions(order_batching.UPPER, 8)

    def test_pool_pressure_exclusions(self):
        """Keep busy-host attempts distinct from all qualifying connection profiles."""
        self.check_exclusions(order_batching.PRESSURE, 3)

    def check_exclusions(self, study, count):
        """Check the host-only failure and ensure no excluded digest was used."""
        self.check_excluded_files(PROBE / study.folder, "validated", count)

    def check_excluded_files(self, folder, profile, count):
        """Validate host exclusions against the given profile's accepted checksums."""
        excluded = read_json(folder / "excluded.json")
        accepted = read_json(folder / profile / "inputs.json")["trials"]
        self.assertEqual(len(excluded), count)
        for name, record in excluded.items():
            with self.subTest(attempt=name):
                self.assertRegex(record["sha256"], r"^[0-9a-f]{64}$")
                self.assertNotIn(record["sha256"], accepted.values())
                order_isolation.verified(record["resources"])
                with self.assertRaisesRegex(
                    ValueError, "Competing physical host activity"
                ):
                    order_isolation.check_host(record["resources"])

    def check_quiet_sweep(self, study, rates):
        """Independently recompute physical CPU limits on each archived trial."""
        report = self.check_sustained(study, rates)
        self.assertEqual(len(report["resources"]), 3)
        for trial in report["resources"].values():
            host = trial["physicalHost"]
            for key in ("baseline", "during"):
                cpu = [p["otherTenths"] for p in host[key]]
                self.assertLessEqual(sum(cpu), 100 * host["cores"] * len(cpu))
                for i in range(5, len(cpu)):
                    self.assertLessEqual(
                        sum(cpu[i - 5 : i + 1]), 150 * host["cores"] * 6
                    )

    def check_sustained(self, study, rates):
        """Count calls and recover the contiguous passing range from individual windows."""
        report = order_batching.replay(PROBE, study)["validated"]
        self.assertEqual(set(report["cases"]), set(map(str, rates)))
        calls = 16 * sum(rates) * 3 * 3
        self.assertEqual(report["reads"], calls * 9 // 10)
        self.assertEqual(report["placed"] + report["rejected"], calls // 10)
        for arm in ("sdk", "ef", "csharp"):
            best = None
            contiguous = True
            for rate in rates:
                case = report["cases"][str(rate)][arm]
                self.assertEqual(len(case["runs"]), 3)
                passed = 0
                for run in case["runs"]:
                    waiting = run["inFlight"] + run["unlaunched"]
                    self.assertEqual(waiting, run["unfinished"])
                    self.assertEqual(len(run["backlogBySecond"]), 16)
                    kept = (
                        run["windowCompletions"] / run["windowArrivals"] >= 0.98
                        and waiting / (rate * 16) <= 0.02
                    )
                    self.assertEqual(run["keptPace"], kept)
                    passed += kept
                self.assertEqual(case["passes"], passed)
                contiguous = contiguous and passed == 3
                if contiguous:
                    best = rate
            self.assertEqual(report["highestPassingCallsPerSecond"][arm], best)

        return report

    def test_saturation_physical_host(self):
        """Catch stale samples, missed coverage, sustained contention and short busy periods."""
        points = [
            {"timeNs": i * 5_000_000_000, "otherTenths": 900, "guestTenths": 5000}
            for i in range(40)
        ]
        data = {
            "before": {"timeNs": 60_000_000_000},
            "after": {"timeNs": 193_000_000_000},
        }
        host = {"cores": 18, "baseline": points[:13], "during": points[12:]}
        order_isolation.check_host(data | {"physicalHost": host})
        noisy = [p | {"otherTenths": 2880} for p in points[20:26]]
        for change in (
            {"baseline": points[1:13]},
            {
                "baseline": [p | {"otherTenths": 1980} for p in points[:12]]
                + [points[12]]
            },
            {"during": points[12:-1]},
            {"during": points[12:18] + points[19:]},
            {"during": points[12:20] + noisy + points[26:]},
            {"during": [points[12]] + [p | {"otherTenths": 1980} for p in points[13:]]},
            {"during": [p | {"guestTenths": 0} for p in points[12:]]},
        ):
            with self.assertRaises(ValueError):
                order_isolation.check_host(data | {"physicalHost": host | change})

    def test_saturation_isolation(self):
        """Reject shared cores, swap, OOMs and short-lived competing workloads."""
        settings = {
            "memory": 3 * 1024**3,
            "swap": 0,
            "nr_throttled": 0,
            "oom": 0,
            "oom_kill": 0,
        }

        def snapshot(t):
            """Return a pair of healthy fixture counters increasing with time."""
            return {
                "timeNs": t,
                "otherContainers": 0,
                "client": settings | {"cpus": "2-9", "usage_usec": t},
                "server": settings | {"cpus": "10-17", "usage_usec": t},
            }

        record = {"before": snapshot(1), "after": snapshot(2), "otherStarts": 0}
        self.assertEqual(order_isolation.verified(record), record)
        for change in (
            {"cpus": "2-9"},
            {"swap": 1024},
            {"oom": 1},
            {"nr_throttled": 1},
        ):
            after = snapshot(2)
            after["server"].update(change)
            with self.assertRaises(ValueError):
                order_isolation.verified(record | {"after": after})
        with self.assertRaises(ValueError):
            order_isolation.verified(record | {"otherStarts": 1})

    def test_saturation_compact_reads(self):
        """Detect altered plans, truncated buffers, invalid revisions and backwards clocks."""
        plan = order_read_write.compact_plan(0, 0, 8, 8000)
        raw = {
            "plan": plan.digest,
            "deltas": [2] * 72,
            "durations": [4] * 72,
            "revisions": [0] * 72,
        }
        reads = order_read_write.expand_reads(raw, plan)
        self.assertEqual(reads["starts"], list(range(2, 145, 2)))
        for change in ({"plan": "wrong"}, {"revisions": [1]}, {"deltas": [-1] * 72}):
            with self.assertRaises(ValueError):
                order_read_write.expand_reads(raw | change, plan)
        for revision in (-1, 3, True):
            with self.assertRaises(ValueError):
                order_read_write.constrain_revision(revision, 0, 2, [[0, 5], [0, 5]])

    def test_saturation_launch_limit(self):
        """Any request still using its slot must delay the corresponding later launch."""
        row = {"horizon": 8192, "stalls": 1}
        times = list(range(8193))
        ends = [t + 1 for t in times]
        ends[0] = 8192
        order_saturation.check_horizon(row, times, times, ends)
        ends[0] += 1
        with self.assertRaises(ValueError):
            order_saturation.check_horizon(row, times, times, ends)
        self.assertEqual(
            order_saturation.backlog(
                [0, 500_000_000, 1_000_000_000], [1, 2_000_000_000, 1_200_000_000]
            ),
            [1, 1] + [0] * 14,
        )

    def check_sweep(self, study, rates):
        """Independently recover the pass counts and the contiguous passing range."""
        folder = PROBE / study.folder / "validated"
        report = order_batching.replay(PROBE, study)["validated"]
        attempts = len(rates) * 6 * 3 * 2048
        self.assertEqual(
            (report["reads"], report["attempts"]), (9 * attempts, attempts)
        )
        self.assertEqual(report["placed"] + report["rejected"], report["attempts"])
        passes = Counter()
        for trial, name in enumerate(study.trials):
            data = read_trials(folder, (name,))[name]
            for row in data["samples"]:
                arm = row["arm"]
                rate = row["scenario"].split("cps")[0]
                run = report["cases"][rate][arm]["runs"][2 * trial + row["round"]]
                reads = row["reads"]
                deadlines = row["targets"] + reads["targets"]
                stop = max(deadlines)
                starts = row["starts"] + reads["starts"]
                finishes = [
                    a + b
                    for a, b in zip(starts, row["ticks"] + reads["ticks"], strict=True)
                ]
                waiting = sum(t > stop for t in starts)
                active = sum(
                    s <= stop < f for s, f in zip(starts, finishes, strict=True)
                )
                self.assertEqual(
                    (run["unlaunched"], run["inFlight"]), (waiting, active)
                )
                self.assertEqual(run["unfinished"], waiting + active)
                self.assertAlmostEqual(run["drainMs"], (max(finishes) - stop) / 1e6)
                duration = 20_480_000_000_000 // int(rate)
                lo, hi = duration // 10, 9 * duration // 10
                offered = sum(lo <= t < hi for t in deadlines)
                done = sum(lo <= t < hi for t in finishes)
                self.assertAlmostEqual(
                    run["windowCallsPerSecond"], done * 1e9 / (hi - lo)
                )
                kept = done / offered >= 0.98 and (active + waiting) / 20480 <= 0.02
                self.assertEqual(run["keptPace"], kept)
                passes[rate, arm] += kept
            del data
        for arm in study.strategies:
            best = None
            contiguous = True
            for rate in rates:
                wins = passes[str(rate), arm]
                self.assertEqual(report["cases"][str(rate)][arm]["passes"], wins)
                contiguous = contiguous and wins >= 5
                if contiguous:
                    best = rate
            self.assertEqual(report["highestPassingCallsPerSecond"][arm], best)

    def test_saturation_backlog(self):
        """Count driver backlog even when launched requests finish almost immediately."""
        row = {
            "targets": [0],
            "starts": [0],
            "ticks": [1],
            "reads": {
                "targets": list(range(10, 1000, 10)),
                "starts": list(range(10, 1000, 10)),
                "ticks": [1] * 99,
            },
            "elapsed": 1001,
        }
        self.assertTrue(order_saturation.pressure(row, 100_000_000)["keptPace"])
        row["reads"]["starts"][-3:] = [999] * 3
        stalled = order_saturation.pressure(row, 100_000_000)
        self.assertFalse(stalled["keptPace"])
        self.assertEqual((stalled["unlaunched"], stalled["inFlight"]), (3, 0))
        # Emptying the queue in the final tenth must not hide lost mid-run capacity.
        row["reads"]["starts"] = [max(t, 901) for t in row["reads"]["targets"]]
        caught_up = order_saturation.pressure(row, 100_000_000)
        self.assertFalse(caught_up["keptPace"])
        self.assertEqual(caught_up["unfinished"], 1)

    def test_read_write_replay(self):
        """Recover versions, read tails and paired write slowdown from the raw clocks."""
        study = order_batching.READ_WRITE
        report = order_batching.replay(PROBE, study)["validated"]
        self.assertEqual((report["reads"], report["attempts"]), (387072, 110592))
        versions = {}
        tails = {}
        writes = {}
        trials = read_trials(PROBE / study.folder / "validated", study.trials)
        for trial, data in trials.items():
            plans = {}
            for row in data["samples"]:
                name, arm = row["scenario"], row["arm"]
                _, load, position = name.split("-")
                reads = row["reads"]
                self.assertEqual(len(reads["rows"]), 128 * int(load[:-1]))
                plan = (row["targets"], row["keys"])
                self.assertEqual(plans.setdefault((row["round"], position), plan), plan)
                response = [
                    s + t - d
                    for s, t, d in zip(
                        row["starts"], row["ticks"], row["targets"], strict=True
                    )
                ]
                writes.setdefault((position, arm, trial, row["round"]), {})[name] = (
                    sorted(response)[-2]
                )
                if not reads["rows"]:
                    continue
                versions.setdefault((name, arm), Counter()).update(
                    r["Revision"] for r in reads["rows"]
                )
                # Nearest-rank p99 leaves floor(n/100) larger observations.
                ticks = sorted(reads["ticks"])
                tails.setdefault((name, arm), []).append(
                    ticks[-1 - len(ticks) // 100] / 1000
                )
        for (name, arm), counts in versions.items():
            case = report["cases"][name]
            stats = case["outcomes"][arm]
            self.assertEqual(stats["versions"], [counts[i] for i in range(3)])
            self.assertEqual(stats["reads"], sum(counts.values()))
            self.assertEqual(
                case["medians"][arm]["readP99Us"], median(tails[name, arm])
            )
            position = name.split("-")[-1]
            ratios = [
                group[name] / group[f"8ms-0r-{position}"]
                for (pos, label, _, _), group in writes.items()
                if (pos, label) == (position, arm)
            ]
            self.assertEqual(len(ratios), 36)
            paired = report["overWriteOnly"][name][arm]["p99ScheduledUs"]
            self.assertAlmostEqual(paired["ratio"], median(ratios))
            self.assertEqual(paired["wins"], sum(r < 1 for r in ratios))

    def test_read_write_atomic_visibility(self):
        """A dual debit cannot become visible on A before a later unchanged B read."""
        bounds = {"A": [[0, 100], [0, 100]], "B": [[0, 100], [0, 100]]}
        changed = {"Id": "A", "Tenant": "local", "Revision": 1, "Available": 1}
        prior = {"Id": "B", "Tenant": "local", "Revision": 0, "Available": 2}
        order = [(1, 80, ("A", "B")), (81, 90, ("A", "B"))]
        order_read_write.constrain(changed, "A", 10, 30, bounds)
        order_read_write.constrain(prior, "B", 20, 50, bounds)
        self.assertTrue(order_read_write.possible(order, bounds))
        order_read_write.constrain(prior, "B", 40, 50, bounds)
        self.assertFalse(order_read_write.possible(order, bounds))
        self.assertTrue(
            order_read_write.possible(
                [(1, 25, ("A",)), (45, 80, ("B",)), (81, 90, ("A", "B"))], bounds
            )
        )

    def test_read_write_corrupt_samples(self):
        """Reject substituted tenants, balances, missing lookups and changed deadlines."""
        study = order_batching.READ_WRITE
        data = read_trials(PROBE / study.folder / "validated", ("first",))["first"]
        row = next(r for r in data["samples"] if r["reads"]["rows"])
        reads = row["reads"]
        stock = reads["rows"][0]
        for key, value in [
            ("Tenant", "other"),
            ("Id", "other"),
            ("Available", 99),
            ("Revision", True),
        ]:
            saved = stock[key]
            stock[key] = value
            with self.assertRaisesRegex(ValueError, "tenant or balance"):
                order_read_write.checked_reads(row, 0, row["round"])
            stock[key] = saved
        reads["targets"][0] += 1
        with self.assertRaisesRegex(ValueError, "deadline|launch order"):
            order_read_write.checked_reads(row, 0, row["round"])
        reads["targets"][0] -= 1
        reads["ticks"].pop()
        with self.assertRaisesRegex(ValueError, "Incomplete stock"):
            order_read_write.checked_reads(row, 0, row["round"])

    def test_shared_stock_replay(self):
        """Rebuild a serial fill from the recorded keys and compare winners and inventory."""
        study = order_batching.SHARED_STOCK
        report = order_batching.replay(PROBE, study)["validated"]
        self.assertEqual(report["attempts"], 110592)
        trials = read_trials(PROBE / study.folder / "validated", study.trials)
        totals = {}
        for data in trials.values():
            plans = {}
            for row in data["samples"]:
                name = row["scenario"]
                demand = [frozenset(keys) for keys in row["keys"]]
                plan = (demand, row["targets"])
                self.assertEqual(
                    plans.setdefault((row["round"], name.split("-")[0]), plan), plan
                )
                counts = totals.setdefault((name, row["arm"]), Counter())
                for start in range(0, 128, 8):
                    group = range(start, start + 8)
                    # Infer shared keys by frequency, independent of the driver's SKU numbering.
                    frequency = Counter(key for i in group for key in demand[i])
                    scarce = {key for key, n in frequency.items() if n > 1}
                    self.assertEqual(sorted(frequency[k] for k in scarce), [5, 5])
                    left = Counter(dict.fromkeys(scarce, 2))
                    consumed = Counter()
                    for i in sorted(group, key=row["targets"].__getitem__):
                        needs = demand[i] & scarce
                        self.assertIn(len(needs), (1, 2))
                        fits = all(left[k] > 0 for k in needs)
                        if fits:
                            left.subtract(needs)
                            counts["serialOrders"] += 1
                            counts["serialLines"] += len(demand[i])
                            counts["serialBoth"] += int(len(needs) == 2)
                        if row["placed"][i]:
                            consumed.update(needs)
                            counts["placed"] += 1
                            counts["lines"] += len(demand[i])
                            counts["both"] += int(len(needs) == 2)
                        elif fits:
                            counts["displaced"] += 1
                            counts["displacedBoth"] += int(len(needs) == 2)
                    self.assertEqual(sorted(consumed.values()), [2, 2])
        self.assertEqual(sum(c["placed"] for c in totals.values()), report["placed"])
        for (name, arm), counts in totals.items():
            actual = report["cases"][name]["outcomes"][arm]
            for key in ("placed", "serialOrders", "lines", "serialLines", "displaced"):
                self.assertEqual(actual[key], counts[key])
            self.assertEqual(len(actual["trials"]), 3)
            for key in ("placed", "lines", "both"):
                self.assertEqual(sum(t[key] for t in actual["trials"]), counts[key])
            both = actual["byNeed"]["AB"]
            self.assertEqual(both["placed"], counts["both"])
            self.assertEqual(both["serial"], counts["serialBoth"])
            self.assertEqual(both["displaced"], counts["displacedBoth"])
            self.assertEqual(counts["placed"] + counts["both"], 2304)

    def test_shared_stock_invalid_outcomes(self):
        """Reject altered shared identities, unbalanced stock and premature stockouts."""
        study = order_batching.SHARED_STOCK
        data = read_trials(PROBE / study.folder / "validated", ("first",))["first"]
        row = data["samples"][0]
        keys = row["keys"][0]
        original = keys[0]
        keys[0] = "other"
        with self.assertRaisesRegex(ValueError, "overlapping basket"):
            list(order_width.checked(data, 0, study))
        keys[0] = original
        row["placed"][row["placed"].index(True)] = False
        with self.assertRaisesRegex(ValueError, "shared stock"):
            list(order_width.checked(data, 0, study))

        # Both A and B sell out, but buyer 0 saw a rejection before either could.
        needs = dict(enumerate(("AB", "A", "A", "B", "B", "A", "B", "AB")))
        batch = {
            "starts": list(range(8)),
            "ticks": [1] * 8,
            "placed": [False, True, True, True, True, False, False, False],
        }
        with self.assertRaisesRegex(ValueError, "before competing"):
            order_width.shared_group(batch, list(needs), needs, 2)
        batch["ticks"][0] = 5
        self.assertEqual(
            order_width.shared_group(batch, list(needs), needs, 2), {0, 1, 3}
        )

    def test_arrival_replay(self):
        """Recover size, scheduled rank and deadline latency directly from archived attempts."""
        study = order_batching.ARRIVALS
        report = order_batching.replay(PROBE, study)["validated"]
        self.assertEqual(
            (report["attempts"], report["placed"], report["rejected"]),
            (110592, 55296, 55296),
        )
        trials = read_trials(PROBE / study.folder / "validated", study.trials)
        expected = {}
        for data in trials.values():
            plans = {}
            for row in data["samples"]:
                name = row["scenario"]
                window = name.split("-")[0]
                widths = list(map(len, row["keys"]))
                plan = (widths, row["targets"])
                self.assertEqual(plans.setdefault((row["round"], window), plan), plan)
                wins, early, late, lag, scheduled = expected.setdefault(
                    (name, row["arm"]), (Counter(), Counter(), Counter(), [], [])
                )
                delays = [
                    s - t for s, t in zip(row["starts"], row["targets"], strict=True)
                ]
                # Nearest-rank p99 is the second largest of 128 observations.
                lag.append(sorted(delays)[-2] / 1000)
                responses = [d + t for d, t in zip(delays, row["ticks"], strict=True)]
                scheduled.append(sorted(responses)[-2] / 1000)
                for start in range(0, 128, 8):
                    self.assertEqual(
                        sorted(widths[start : start + 8]), [2, 2, 5, 5, 10, 10, 15, 15]
                    )
                    group = range(start, start + 8)
                    order = sorted(group, key=row["targets"].__getitem__)
                    first = set(order[:4])
                    gap = row["starts"][order[4]] - row["starts"][order[3]]
                    if gap < 1_000_000:
                        late["close"] += 1
                        late["closeWins"] += sum(row["placed"][j] for j in order[4:])
                    early.update(widths[i] for i in first)
                    for i in group:
                        if row["placed"][i]:
                            wins[widths[i]] += 1
                            if i not in first:
                                late["wins"] += 1
        for (name, arm), (wins, early, late, lag, scheduled) in expected.items():
            actual = report["cases"][name]["outcomes"][arm]
            self.assertEqual(len(lag), 36)
            self.assertEqual(actual["p99LagUs"], median(lag))
            self.assertEqual(actual["p99ScheduledUs"], median(scheduled))
            self.assertEqual(actual["lateWins"], late["wins"])
            self.assertEqual(actual["cutoff"]["under1ms"], late["close"])
            self.assertEqual(actual["cutoff"]["lateWinsUnder1ms"], late["closeWins"])
            self.assertEqual(sum(actual["arrivalRankWins"]), 2304)
            for size in (2, 5, 10, 15):
                self.assertEqual(
                    actual["bySize"][str(size)],
                    {"attempts": 1152, "placed": wins[size], "early": early[size]},
                )

    def test_arrival_rejects_damaged_schedule(self):
        """Reject altered deadlines, early dispatch, wrong keys and unbalanced stock."""
        study = order_batching.ARRIVALS
        data = read_trials(PROBE / study.folder / "validated", ("first",))["first"]
        row = next(r for r in data["samples"] if r["scenario"] == "40ms-last")
        row["targets"][0] += 1
        with self.assertRaisesRegex(ValueError, "arrival schedule"):
            list(order_width.checked(data, 0, study))
        row["targets"][0] -= 1
        i = row["targets"].index(min(row["targets"]))
        start = row["starts"][i]
        row["starts"][i] = row["targets"][i] - 1
        with self.assertRaisesRegex(ValueError, "Early arrival"):
            list(order_width.checked(data, 0, study))
        row["starts"][i] = start
        row["keys"][i].reverse()
        with self.assertRaisesRegex(ValueError, "lock order"):
            list(order_width.checked(data, 0, study))
        row["keys"][i].reverse()
        row["placed"][row["placed"].index(False)] = True
        row["placed"][row["placed"].index(True, 8)] = False
        with self.assertRaisesRegex(ValueError, "Oversold"):
            list(order_width.checked(data, 0, study))

    def test_mixed_width_replay(self):
        """Recover line throughput, acceptance by size and launch balance from raw keys."""
        study = order_batching.MIXED_WIDTH
        report = order_batching.replay(PROBE, study)["validated"]
        self.assertEqual(
            (report["attempts"], report["placed"], report["rejected"]),
            (110592, 82944, 27648),
        )
        trials = read_trials(PROBE / study.folder / "validated", study.trials)
        for position in ("first", "last"):
            name = f"mixed-limited-{position}"
            case = report["cases"][name]
            rates = {}
            wins = Counter()
            slots = Counter()
            for trial, data in trials.items():
                for row in data["samples"]:
                    if row["scenario"] != name:
                        continue
                    widths = [len(keys) for keys in row["keys"]]
                    for slot in range(8):
                        self.assertEqual(
                            Counter(widths[slot::8]), {2: 4, 5: 4, 10: 4, 15: 4}
                        )
                    lines = 0
                    for i, placed in enumerate(row["placed"]):
                        if placed:
                            wins[row["arm"], widths[i]] += 1
                            slots[row["arm"], i % 8] += 1
                            lines += widths[i]
                    rates.setdefault((trial, row["round"]), {})[row["arm"]] = (
                        lines / row["elapsed"]
                    )
            self.assertEqual(len(rates), 36)
            for arm in ("sdk", "ef", "csharp"):
                total = case["outcomes"][arm]
                self.assertEqual(total["slotWins"], [slots[arm, i] for i in range(8)])
                self.assertEqual(sum(total["slotWins"]), 2304)
                for width in (2, 5, 10, 15):
                    self.assertEqual(
                        total["bySize"][str(width)],
                        {"attempts": 1152, "placed": wins[arm, width]},
                    )
            for control in ("ef", "csharp"):
                ratios = [r["sdk"] / r[control] for r in rates.values()]
                effect = case["sdkOver"][control]["linesPerSecond"]
                self.assertAlmostEqual(effect["ratio"], median(ratios))
                self.assertEqual(effect["wins"], sum(r > 1 for r in ratios))

    def test_mixed_width_rejects_wrong_waves(self):
        """Reject lock permutations, launch skew and overselling despite correct global counts."""
        study = order_batching.MIXED_WIDTH
        data = read_trials(PROBE / study.folder / "validated", ("first",))["first"]
        row = next(r for r in data["samples"] if r["scenario"] == "mixed-limited-last")
        keys = row["keys"][0]
        keys.reverse()
        with self.assertRaisesRegex(ValueError, "lock order"):
            list(order_width.checked(data, 0, study))
        keys.reverse()
        row["starts"][0] = row["starts"][1] + 1
        with self.assertRaisesRegex(ValueError, "launch order|Overlapping waves"):
            list(order_width.checked(data, 0, study))
        row["starts"][0] = 0
        row["placed"][row["placed"].index(False)] = True
        row["placed"][row["placed"].index(True, 8)] = False
        with self.assertRaisesRegex(ValueError, "Oversold"):
            list(order_width.checked(data, 0, study))

    def test_ordered_limit_replay(self):
        """Recount the changed exchanges and recover equal-size rates from both archives."""
        pair = order_batching.LIMIT_PAIR
        result = order_batching.planner_report(PROBE, PROBE, pair)
        self.assertEqual(result["orders"], 294912)
        runs = []
        for study in (pair.before, pair.after):
            rates = {}
            counts = Counter()
            trials = read_trials(PROBE / study.folder / "validated", study.trials)
            for name, trial in trials.items():
                for row in trial["samples"]:
                    if row["arm"] == "sdk" and row["shared"]:
                        rates[row["width"], name, row["round"]] = 128 / row["elapsed"]
                for profile in trial["profiles"]:
                    if profile["arm"] == "sdk":
                        for sample in profile["samples"]:
                            counts[profile["width"], len(sample["turns"])] += 1
            for width in (13, 14, 15, 16):
                extra = int(study is pair.before and width >= 15)
                self.assertEqual(counts[width, width + 2 + extra], 128)
            runs.append(rates)
        old, new = runs
        for width in (13, 14, 15, 16):
            paired = [new[k] / old[k] for k in old if k[0] == width]
            stats = result["afterOverBefore"][f"shared-{width}"]["sdk"]
            self.assertAlmostEqual(stats["ordersPerSecond"]["ratio"], median(paired))
            self.assertEqual(len(paired), 48)

    def test_ordered_limit_rejects_split_writes(self):
        """The revised writer must put all inserts after the fence in a single exchange."""
        pair = order_batching.LIMIT_PAIR
        data = read_trials(PROBE / pair.before.folder / "validated", ("first",))[
            "first"
        ]
        with self.assertRaisesRegex(ValueError, "database exchange"):
            order_width.profile({"first": data}, pair.after)

    def test_limit_control(self):
        """Verify adjacent 16/32 timings, identical traces and separate wire contracts."""
        study = order_batching.LIMIT_CONTROL
        report = order_batching.replay(PROBE, study)["validated"]
        self.assertEqual(report["orders"], 73728)
        trials = read_trials(PROBE / study.folder / "validated", study.trials)
        ratios = []
        for data in trials.values():
            rows = [
                row for row in data["samples"] if row["shared"] and row["width"] == 15
            ]
            self.assertEqual(sum(r["arm"] == "sdk" for r in rows[::2]), 6)
            for i in range(0, len(rows), 2):
                clocks = {r["arm"]: r["elapsed"] for r in rows[i : i + 2]}
                ratios.append(clocks["split"] / clocks["sdk"])
        result = report["cases"]["shared-15"]["sdkOver"]["split"]["ordersPerSecond"]
        self.assertAlmostEqual(median(ratios), result["ratio"])
        for width in (13, 14, 15, 16):
            profile = report["profile"][str(width)]
            self.assertEqual(profile["sdk"]["writeTrips"], 1)
            self.assertEqual(profile["split"]["writeTrips"], 1 if width < 15 else 2)
        first = trials["first"]
        other = next(c for c in first["checks"] if c["arm"] == "split" and c["placed"])
        other["TraceOrder"].reverse()
        with self.assertRaisesRegex(ValueError, "operation order"):
            order_width.preflight(first, study)

    def test_foreach_scheduled_latency(self):
        """The combined percentile must weight individual calls and include launch delays."""
        row = {
            "commands": None,
            "pauseNs": 0,
            "elapsed": 1000000,
            "starts": [5000, 3000],
            "targets": [2000, 1000],
            "ticks": [9000, 20000],
            "keys": [["a", "b"], ["c"] * 5],
            "reads": {"starts": [1000] * 98, "ticks": [1000] * 98, "targets": [0] * 98},
        }
        stats = order_tail.basket_latencies(row)
        self.assertEqual(stats["mixedP99Us"], 12)
        self.assertEqual(stats["orderP99ByWidthUs"], {"2": 12, "5": 22})
        with self.assertRaises(ValueError):
            order_tail.basket_latencies(row | {"commands": []})

    def test_foreach_mixed_replay(self):
        """Recompute balanced fixed and variable comparisons across all offers and widths."""
        report = order_batching.replay(PROBE, order_batching.FOREACH)["validated"]
        self.check_exclusions(order_batching.FOREACH, 1)
        self.assertEqual(report["reads"], 11980800)
        self.assertEqual(report["placed"] + report["rejected"], 1331200)
        for width, trips in (("2", 4), ("5", 5), ("8", 5), ("10", 5), ("15", 5)):
            for arm in ("fixed", "foreach"):
                wire = report["wire"][width][arm]
                self.assertEqual(wire["roundTrips"], trips)
                self.assertEqual(wire["orders"], 256)
        for rate in (20000, 32000):
            case = report["cases"][f"{rate}cps-first"]
            rows = case["windows"]
            self.assertEqual(
                Counter(w["order"][0] for w in rows), {"fixed": 4, "foreach": 4}
            )
            for window in rows:
                for arm in ("fixed", "foreach"):
                    sample = window[arm]
                    self.assertEqual(sample["reads"], rate * 16 * 9 // 10)
                    self.assertEqual(
                        {k: v["attempts"] for k, v in sample["bySize"].items()},
                        {str(width): rate * 16 // 40 for width in (2, 5, 10, 15)},
                    )
            for key in (
                "windowCallsPerSecond",
                "mixedP99Us",
                "p99ScheduledUs",
                "bytesPerCall",
            ):
                ratios = [w["foreach"][key] / w["fixed"][key] for w in rows]
                paired = case["foreachVsFixed"][key]
                self.assertEqual(paired["databaseRatios"], ratios)
                self.assertEqual(paired["pairedRatio"], median(ratios))
                self.assertEqual(paired["higher"], sum(r > 1 for r in ratios))

    def test_variable_basket_replay(self):
        """Check command counts for all admitted nonempty baskets independently of timings."""
        study = order_batching.VARIABLE
        report = order_batching.replay(PROBE, study)["validated"]
        self.assertEqual(report["orders"], 16 * 3 * 32)
        for size in range(1, 17):
            row = report["wire"][str(size)]
            self.assertEqual(row["sdk"]["roundTrips"], min(5, size + 2))
            self.assertEqual(row["sdk"]["writeTrips"], 1)
            for arm in ("ef", "csharp"):
                self.assertEqual(row[arm]["roundTrips"], size + 2)

    def test_variable_basket_rejects_damaged_evidence(self):
        """A reused occurrence or incomplete outbox failure must invalidate replay."""
        study = order_batching.VARIABLE
        trials = read_trials(PROBE / study.folder / "validated", study.trials)
        data = trials["first"]
        small, large = [
            row
            for row in data["checks"]
            if row["arm"] == "sdk" and row["placed"] and row["width"] in (1, 16)
        ]
        large["TraceOrder"][0] = small["TraceOrder"][0]
        large["DefinitionOrder"] = sorted(large["TraceOrder"])
        with self.assertRaisesRegex(ValueError, "occurrence"):
            order_width.variable_summary(trials, study)
        data["conflicts"][0]["operations"] -= 1
        with self.assertRaisesRegex(ValueError, "outbox conflict"):
            order_width.preflight(data, study)

    def test_write_dispatch_replay(self):
        """Unrotate the clocks independently and require every paired observation."""
        study = order_batching.WRITE_DISPATCH
        result = order_batching.replay(PROBE, study)["validated"]
        self.assertEqual(result["pairs"], 768)
        trials = read_trials(PROBE / study.folder / "validated", study.trials)
        for width in (15, 16):
            deltas = [
                (row["a"] - row["b"]) * (1 if row["splitFirst"] else -1)
                for trial in trials.values()
                for row in trial["samples"]
                if row["width"] == width
            ]
            case = result["cases"][str(width)]
            self.assertEqual(median(deltas) / 1000, case["extraUs"])
            self.assertEqual(
                sum(d > 0 for d in deltas), case["togetherOverSplit"]["faster"]
            )
        row = trials["second"]["samples"][0]
        row["splitFirst"] = not row["splitFirst"]
        with self.assertRaisesRegex(ValueError, "submission order"):
            order_width.dispatch_summary(trials, study)

    def test_batch_limit_replay(self):
        """Compare raw elapsed clocks across the boundary and count every framed reply."""
        study = order_batching.BATCH_LIMIT
        report = order_batching.replay(PROBE, study)["validated"]
        self.assertEqual(report["orders"], 110592)
        trials = read_trials(PROBE / study.folder / "validated", study.trials)
        elapsed = {}
        trips = Counter()
        for name, data in trials.items():
            for row in data["samples"]:
                if row["shared"] and row["arm"] == "sdk":
                    elapsed[name, row["round"], row["width"]] = row["elapsed"]
            for record in data["profiles"]:
                for sample in record["samples"]:
                    trips[record["arm"], record["width"], len(sample["turns"])] += 1
        ratios = [
            elapsed[name, r, 14] / elapsed[name, r, 15]
            for name in trials
            for r in range(12)
        ]
        paired = report["versusPrevious"]["shared-15"]["sdk"]["ordersPerSecond"]
        self.assertAlmostEqual(paired["ratio"], median(ratios))
        self.assertEqual(paired["wins"], sum(x > 1 for x in ratios))
        for width, expected in ((13, 15), (14, 16), (15, 18), (16, 19)):
            self.assertEqual(trips["sdk", width, expected], 96)
            for arm in ("ef", "csharp"):
                self.assertEqual(trips[arm, width, width + 2], 96)

    def test_batch_limit_tail(self):
        """Distinguish a single outbox insert from a second creation batch on the wire."""
        study = order_batching.BATCH_LIMIT
        data = read_trials(PROBE / study.folder / "validated", ("first",))["first"]
        groups = order_width.preflight(data, study)
        self.assertEqual(groups, {13: [15], 14: [16], 15: [16, 1], 16: [16, 2]})
        for record in data["profiles"]:
            width = record["width"]
            if record["arm"] == "sdk" and width in (15, 16):
                sample = record["samples"][0]
                sample["turns"][-2]["tags"] = [
                    "SELECT 1" if width == 15 else "INSERT 0 1"
                ]
                expected = order_width.commands("sdk", width, groups[width])
                with self.assertRaisesRegex(ValueError, "database exchange"):
                    order_width.durations(sample, expected, width)

    def test_batch_limit_conflicts(self):
        """Fail replay on an incomplete SDK operation prefix or a missing control conflict."""
        study = order_batching.BATCH_LIMIT
        data = read_trials(PROBE / study.folder / "validated", ("first",))["first"]
        conflict = next(
            c for c in data["conflicts"] if c["width"] == 15 and c["arm"] == "sdk"
        )
        self.assertEqual(conflict["operations"], 32)
        conflict["operations"] -= 1
        with self.assertRaisesRegex(ValueError, "outbox conflict"):
            order_width.preflight(data, study)
        conflict["operations"] += 1
        data["conflicts"].pop()
        with self.assertRaisesRegex(ValueError, "outbox conflict"):
            order_width.preflight(data, study)

    def test_planner_replay(self):
        """Recount physical exchanges and reconstruct old/new throughput from raw clocks."""
        report = order_batching.planner_report(PROBE, PROBE)
        runs = []
        for study in (order_batching.PLANNER_BASE, order_batching.PLANNER):
            trials = read_trials(PROBE / study.folder / "validated", study.trials)
            rates = {}
            turns = Counter()
            for trial, data in trials.items():
                for row in data["samples"]:
                    if row["arm"] == "sdk" and row["shared"] and row["width"] == 9:
                        rates[trial, row["round"]] = len(row["ticks"]) / row["elapsed"]
                for record in data["profiles"]:
                    if record["arm"] == "sdk":
                        for sample in record["samples"]:
                            turns[record["width"], len(sample["turns"])] += 1
            runs.append((rates, turns))
        (old, previous), (new, updated) = runs
        ratios = [new[key] / old[key] for key in old]
        paired = report["afterOverBefore"]["shared-9"]["sdk"]["ordersPerSecond"]
        self.assertAlmostEqual(median(ratios), paired["ratio"])
        self.assertEqual(sum(r > 1 for r in ratios), paired["wins"])
        self.assertEqual(previous[9, 13], 128)
        for width in (2, 5, 6, 7, 8, 9, 10):
            self.assertEqual(updated[width, width + 2], 128)

    def test_planner_rejects_unmatched_runs(self):
        """Reject control library drift, a no-op DLL swap and unbalanced trial order."""
        studies = order_batching.PLANNER_BASE, order_batching.PLANNER
        old, new = [
            read_json(PROBE / s.folder / "validated/inputs.json") for s in studies
        ]
        changed = new["binaries"] | {"matrix.dll": "0" * 64}
        for edit in (
            {"binaries": changed},
            {"binaries": old["binaries"]},
            {"order": new["order"][::-1]},
        ):
            with self.subTest(edit=tuple(edit)), self.assertRaises(ValueError):
                order_batching.validate_pair([old, new | edit], studies)

    def test_planner_rejects_split_wire_sequence(self):
        """Require the fixed planner to issue all eleven nine-lock creations with the update."""
        study = order_batching.PLANNER_BASE
        data = read_trials(PROBE / study.folder / "validated", ("first",))["first"]
        record = next(
            row for row in data["profiles"] if row["arm"] == "sdk" and row["width"] == 9
        )
        groups = order_width.preflight(data, order_batching.PLANNER)
        expected = order_width.commands("sdk", 9, groups[9])
        with self.assertRaisesRegex(ValueError, "database exchange"):
            order_width.durations(record["samples"][0], expected, 9)

    def test_basket_width_replay(self):
        """Recompute exchange counts and matched rates independently from each raw trial."""
        study = order_batching.WIDTH
        verified = order_batching.replay(PROBE, study)["validated"]
        trials = read_trials(PROBE / study.folder / "validated", study.trials)
        counts = Counter()
        measured = profiled = 0
        ratios = []
        for data in trials.values():
            durations = {}
            for row in data["samples"]:
                measured += len(row["ticks"])
                if row["shared"] and row["width"] == 9:
                    durations[row["round"], row["arm"]] = row["elapsed"]
            for r in range(data["rounds"]):
                ratios.append(durations[r, "ef"] / durations[r, "sdk"])
            for record in data["profiles"]:
                width, arm = record["width"], record["arm"]
                for sample in record["samples"]:
                    counts[width, arm, len(sample["turns"])] += 1
                    profiled += 1
        self.assertEqual(measured, verified["orders"])
        self.assertEqual(profiled, 3 * 7 * 3 * 32)
        self.assertAlmostEqual(
            median(ratios),
            verified["cases"]["shared-9"]["sdkOver"]["ef"]["ordersPerSecond"]["ratio"],
        )
        for width in (2, 5, 6, 7, 8, 9, 10):
            for arm in ("sdk", "ef", "csharp"):
                trips = verified["profile"][str(width)][arm]["roundTrips"]
                self.assertEqual(counts[width, arm, trips], 96)

    def test_basket_width_controls(self):
        """Reject broken barriers, failed final-lock rollback and mismatched execution order."""
        study = order_batching.WIDTH
        data = read_trials(PROBE / study.folder / "validated", ("first",))["first"]
        row = data["samples"][0]
        row["starts"] = [0] * len(row["ticks"])
        with self.assertRaises(ValueError):
            list(order_width.checked(data, 0, study))
        data["checks"][0]["placed"] = True
        with self.assertRaisesRegex(ValueError, "preflight"):
            order_width.preflight(data, study)
        sdk = next(
            check
            for check in data["checks"]
            if check["width"] == 5 and check["arm"] == "sdk" and check["placed"]
        )
        self.assertEqual(order_width.creation_groups(sdk), [5, 2])
        sdk["DefinitionOrder"] = sdk["TraceOrder"]
        with self.assertRaisesRegex(ValueError, "transition evidence"):
            order_width.creation_groups(sdk)

    def test_basket_width_exchanges(self):
        """Detect a merged response even when it retains the same SQL completion tags."""
        study = order_batching.WIDTH
        data = read_trials(PROBE / study.folder / "validated", ("first",))["first"]
        record = next(
            r for r in data["profiles"] if r["arm"] == "sdk" and r["width"] == 5
        )
        sample = record["samples"][0]
        turns = sample["turns"]
        expected = [t["tags"].copy() for t in turns]
        self.assertEqual(len(turns), 8)
        with self.assertRaisesRegex(ValueError, "clock"):
            order_width.durations(sample | {"elapsed": 1}, expected, 5)
        turns[5]["tags"].extend(turns.pop(6)["tags"])
        with self.assertRaisesRegex(ValueError, "exchange"):
            order_width.durations(sample, expected, 5)

    def test_quantity_replay(self):
        """Recount successful lines and recompute paired delivery rates from both rotations."""
        studies = (order_batching.QUANTITY, order_batching.QUANTITY_REVERSE)
        totals = Counter()
        ratios = []
        for study in studies:
            order_batching.replay(PROBE, study)
            raw = read_trials(PROBE / study.folder / "validated", study.trials)
            for trial in raw.values():
                rates = {}
                for row in trial["samples"]:
                    if row["scenario"] != "mixed-limited":
                        continue
                    arm = row["arm"]
                    delivered = 0
                    for size, accepted in zip(
                        row["quantities"], row["placed"], strict=True
                    ):
                        totals[arm, size, "attempts"] += 1
                        if accepted:
                            delivered += size
                            totals[arm, size, "placed"] += 1
                    totals[arm, "units"] += delivered
                    rates[row["round"], arm] = delivered / row["elapsed"]
                for r in range(trial["rounds"]):
                    ratios.append(rates[r, "sdk"] / rates[r, "ef"])
        report = order_batching.quantity_comparison(PROBE)
        self.assertEqual(report, read_json(PROBE / "quantity/combined.json"))
        case = report["cases"]["mixed-limited"]
        self.assertAlmostEqual(
            median(ratios), case["sdkOver"]["ef"]["unitsPerSecond"]["ratio"]
        )
        for arm, result in case["outcomes"].items():
            self.assertEqual(result["units"], totals[arm, "units"])
            self.assertEqual(
                result["units"] + result["remaining"], 8 * 16 * len(ratios)
            )
            for size in (1, 3):
                for label in ("placed", "attempts"):
                    self.assertEqual(
                        totals[arm, size, label], result["bySize"][str(size)][label]
                    )

    def test_quantity_checks(self):
        """Distinguish legal leftover stock from an oversell or an avoidable rejection."""
        study = order_batching.QUANTITY
        data = read_trials(PROBE / study.folder / "validated", ("first",))["first"]
        case = next(c for c in study.scenarios if c[0] == "mixed-limited")
        row = next(
            r for r in data["samples"] if r["scenario"] == case[0] and r["round"] == 0
        )
        # Four small baskets and a large one use seven units. All remaining requests
        # need three. With just three small winners the fourth one should still fit.
        placed = row["placed"].copy()
        placed[:8] = [True, True, True, False, True, False, True, False]
        result = order_multi.quantity_metrics(
            row | {"placed": placed}, case, data["frequency"], 0, 0
        )
        self.assertGreaterEqual(result["remaining"], 1)
        for index in (3, 6):
            invalid = placed.copy()
            invalid[index] = not invalid[index]
            with self.assertRaisesRegex(ValueError, "Oversold"):
                order_multi.quantity_metrics(
                    row | {"placed": invalid}, case, data["frequency"], 0, 0
                )
        sizes = row["quantities"].copy()
        sizes[0], sizes[1] = sizes[1], sizes[0]
        with self.assertRaisesRegex(ValueError, "quantities"):
            order_multi.quantity_metrics(
                row | {"quantities": sizes}, case, data["frequency"], 0, 0
            )
        data["checks"]["sdk"]["partial"] = [True, False, False]
        with self.assertRaisesRegex(ValueError, "partial-stock"):
            list(order_multi.checked(data, 0, study.strategies, study.two_line))

    def test_fairness_replay(self):
        """Reconstruct buyer counts, actual idle gaps and common winners from raw requests."""
        study = order_batching.FAIRNESS
        result = order_batching.replay(PROBE, study)["validated"]
        trials = read_trials(PROBE / study.folder / "validated", study.trials)
        total = 0
        for case, clients, _ in study.scenarios:
            counts = Counter()
            gaps = []
            shared = 0
            for data in trials.values():
                samples = [row for row in data["samples"] if row["scenario"] == case]
                shared += sum(
                    all(group)
                    for group in zip(*(r["placed"] for r in samples), strict=True)
                )
                total += sum(len(row["ticks"]) for row in samples)
                row = next(r for r in samples if r["arm"] == "sdk")
                # Group by buyer using canonical basket ids. Recover visit order from
                # timestamps without reading either the route or the scheduled delays.
                for base in range(0, len(row["ticks"]), data["count"]):
                    for lane in range(clients):
                        ids = range(base + lane, base + data["count"], clients)
                        counts[sum(row["placed"][i] for i in ids)] += 1
                        for i, j in pairwise(
                            sorted(ids, key=row["starts"].__getitem__)
                        ):
                            gaps.append(
                                row["starts"][j] - row["starts"][i] - row["ticks"][i]
                            )
            report = result["cases"][case]
            self.assertEqual(shared, report["sameWinnerAllArms"])
            sdk = report["arms"]["sdk"]
            self.assertEqual([counts[i] for i in range(17)], sdk["winsHistogram"])
            self.assertEqual(counts.total(), sdk["buyers"])
            self.assertAlmostEqual(median(gaps) / 1e6, sdk["medianGapMs"])
            deviation = sum(abs(i - 8) * n for i, n in counts.items()) / counts.total()
            self.assertAlmostEqual(deviation, sdk["meanAbsoluteDeviation"])
        self.assertEqual(total, result["attempts"])
        self.assertEqual(total // 2, result["placed"])
        self.assertEqual(total // 2, result["rejected"])

    def test_fairness_persistent_pace(self):
        """Match the same routes and jitter, then rank buyers by their actual planned waits."""
        study = order_batching.TEMPO
        case = order_batching.replay(PROBE, study)["validated"]["cases"][
            "random-tempo-paced"
        ]
        matched = read_trials(
            PROBE / order_batching.FAIRNESS.folder / "validated", ("first",)
        )["first"]
        base = next(r for r in matched["samples"] if r["scenario"] == "random-paced")
        data = read_trials(PROBE / study.folder / "validated", ("first",))["first"]
        for row in data["samples"]:
            self.assertEqual(base["routes"], row["routes"])
            wins = [[] for _ in range(8)]
            for cohort in range(data["rounds"]):
                offsets = []
                for lane in range(8):
                    i = cohort * 8 + lane
                    before, after = base["pausesMs"][i], row["pausesMs"][i]
                    self.assertEqual(after[0], 0)
                    differences = {
                        a - b for a, b in zip(after[1:], before[1:], strict=True)
                    }
                    self.assertEqual(len(differences), 1)
                    offsets.append(differences.pop())
                self.assertEqual(sorted(offsets), list(range(0, 6000, 750)))
                start = cohort * data["count"]
                for rank, lane in enumerate(sorted(range(8), key=offsets.__getitem__)):
                    wins[rank].append(
                        sum(row["placed"][start + lane : start + data["count"] : 8])
                    )
            self.assertEqual(
                [sum(w) / len(w) for w in wins],
                case["arms"][row["arm"]]["meanWinsByTempo"],
            )

    def test_fairness_controls(self):
        """Reject substituted permutations, skipped waits and winners moved across SKUs."""
        study = order_batching.FAIRNESS
        data = read_trials(PROBE / study.folder / "validated", ("first",))["first"]
        case = next(c for c in study.scenarios if c[0] == "random-paced")
        row = next(r for r in data["samples"] if r["scenario"] == case[0])
        routes = row["routes"].copy()
        routes[0] = routes[0][::-1]
        pauses = row["pausesMs"].copy()
        pauses[0] = [0] * len(pauses[0])
        starts = row["starts"].copy()
        first, second = (basket * case[1] for basket in row["routes"][0][:2])
        starts[second] = starts[first] + row["ticks"][first]
        placed = row["placed"].copy()
        placed[placed.index(True)] = False
        placed[placed.index(False, case[1])] = True
        for change in (
            {"routes": routes},
            {"pausesMs": pauses},
            {"starts": starts},
            {"placed": placed},
            {"second": row["first"]},
        ):
            with self.subTest(change=tuple(change)), self.assertRaises(ValueError):
                order_fairness.outcomes(row | change, 0, case, data["frequency"])
        samples = data["samples"].copy()
        samples[:2] = samples[1::-1]
        with self.assertRaisesRegex(ValueError, "Unpaired"):
            list(order_fairness.checked(data | {"samples": samples}, 0, study))

    def test_fairness_prediction_excludes_ties(self):
        """Omit a tied fourth place without discarding rankings on unrelated SKUs."""
        starts = [0, 1, 2, 3, 3, 5, 6, 7, 7, 6, 5, 4, 3, 2, 1, 0]
        untied = order_multi.first_starters(starts, 8, 4, omit_ties=True)
        self.assertEqual(untied, {12, 13, 14, 15})
        self.assertEqual(
            order_multi.first_starters(starts, 8, 4), untied | {0, 1, 2, 3}
        )

    def test_traffic_schedule_and_stock(self):
        """Reject buyer overlap, broken barriers and stock shifted between groups."""
        study = order_batching.FLOW
        folder = PROBE / study.folder / "validated"
        data = read_trials(folder, ("first",))["first"]
        case = next(c for c in study.scenarios if c[0] == "wave-clustered")
        row = next(r for r in data["samples"] if r["scenario"] == case[0])
        result = order_multi.traffic_metrics(row, case, data["frequency"])
        self.assertEqual(
            (result["placed"], result["rejected"], result["overlaps"]), (64, 64, 0)
        )
        placed = row["placed"].copy()
        placed[0], placed[32] = placed[32], placed[0]
        for change in (
            {"stock": [4] * 16},
            {"placed": placed},
            {"starts": row["starts"][:-1]},
            {"starts": [False] * 128},
            {"starts": [0] * 128},
            {"starts": [row["elapsed"]] * 128},
            {"first": row["second"], "second": row["first"]},
        ):
            with self.subTest(change=tuple(change)), self.assertRaises(ValueError):
                order_multi.traffic_metrics(row | change, case, data["frequency"])

        # Move the next request for the first buyer to finish into the preceding
        # wave. This preserves per-buyer order but violates the group barrier.
        ends = [s + t for s, t in zip(row["starts"][:8], row["ticks"][:8], strict=True)]
        lane = ends.index(min(ends))
        starts = row["starts"].copy()
        starts[8 + lane] = ends[lane]
        with self.assertRaisesRegex(ValueError, "barrier"):
            order_multi.traffic_metrics(
                row | {"starts": starts}, case, data["frequency"]
            )

    def test_traffic_comparison(self):
        """Recompute paired pacing, tail and clustering ratios from both raw rotations."""
        studies = (order_batching.FLOW, order_batching.FLOW_REVERSE)
        throughput, p99, allocations = [], [], []
        wins = Counter()
        early = 0
        for study in studies:
            order_batching.replay(PROBE, study)
            for trial in read_trials(
                PROBE / study.folder / "validated", study.trials
            ).values():
                batches = {
                    (r["round"], r["scenario"], r["arm"]): r for r in trial["samples"]
                }
                for index in range(trial["rounds"]):
                    even = batches[index, "flow-even", "sdk"]
                    burst = batches[index, "flow-clustered", "sdk"]
                    ef = batches[index, "flow-clustered", "ef"]
                    wave = batches[index, "wave-even", "sdk"]
                    self.assertEqual(sum(burst["placed"]), 64)
                    wins.update(sum(even["placed"][i::8]) for i in range(8))
                    for g in range(0, 128, 8):
                        requests = zip(
                            even["starts"][g : g + 8],
                            even["placed"][g : g + 8],
                            strict=True,
                        )
                        early += sum(
                            placed
                            for _, placed in sorted(requests, key=lambda x: x[0])[:4]
                        )
                    throughput.append(wave["elapsed"] / even["elapsed"])
                    p99.append(sorted(burst["ticks"])[-2] / sorted(ef["ticks"])[-2])
                    allocations.append(burst["allocated"] / even["allocated"])
        report = order_batching.traffic_comparison(PROBE)
        buyers = report["cases"]["flow-even"]["buyerOutcomes"]["sdk"]
        self.assertEqual(buyers["winsHistogram"], [wins[n] for n in range(17)])
        self.assertEqual(buyers["earliestHalfPlaced"], early)
        self.assertEqual(buyers["placed"], 72 * 64)
        self.assertEqual(
            report["cases"]["flow-clustered"]["buyerOutcomes"]["sdk"]["winsHistogram"][
                8
            ],
            72 * 8,
        )
        self.assertEqual(report, read_json(PROBE / "flow/combined.json"))
        self.assertEqual((report["placed"], report["rejected"]), (73728, 73728))
        self.assertAlmostEqual(
            report["flowOverWave"]["even"]["sdk"]["ordersPerSecond"]["ratio"],
            median(throughput),
        )
        self.assertAlmostEqual(
            report["cases"]["flow-clustered"]["sdkOver"]["ef"]["p99Us"]["ratio"],
            median(p99),
        )
        self.assertAlmostEqual(
            report["clusteredOverEven"]["flow"]["sdk"]["bytes"]["ratio"],
            median(allocations),
        )
        for name, case in report["cases"].items():
            for overlap in case["medianOverlappingGroups"].values():
                if name.startswith("wave-"):
                    self.assertEqual(overlap, 0)
                else:
                    self.assertGreater(overlap, 0)

    def test_stockout_write_plans(self):
        """Count committed saves separately from the first private updates that roll back."""
        for study in (order_batching.STOCK_COUNTERS, order_batching.ORDERED_COUNTERS):
            report = order_batching.replay(PROBE, study)["validated"]
            self.assertNotIn("sdkOver", report["cases"]["limited-last"])
            self.assertEqual(report["attempts"], 18432 * len(study.strategies))
        folder = PROBE / order_batching.ORDERED_COUNTERS.folder / "validated"
        data = read_trials(folder, ("first",))["first"]
        row = next(
            r
            for r in data["samples"]
            if r["arm"] == "sdk" and r["scenario"] == "limited-last"
        )
        stats = order_multi.plan_metrics(row, False, stock=True, ordered=True)
        saves = [
            item for item in row["initial"] if not item["sql"].startswith("UPDATE")
        ]
        self.assertEqual(sum(x["rows"] for x in saves), 4 * 5)
        self.assertAlmostEqual(
            stats["planningUs"], sum(x["planningMs"] for x in saves) * 1000 / 4
        )
        with self.assertRaises(ValueError):
            order_multi.scarcity_metrics(row, ("limited-last", 8, 4), data["frequency"])
        for prefix, change in (
            ("UPDATE", {"calls": 4, "rows": 4}),
            ("WITH", {"sql": "WITH changed AS (UPDATE missing)"}),
            ("INSERT", {"plans": -1}),
        ):
            initial = row["initial"].copy()
            index = next(
                i for i, x in enumerate(initial) if x["sql"].startswith(prefix)
            )
            initial[index] = initial[index] | change
            with self.assertRaises(ValueError):
                order_multi.plan_metrics(
                    row | {"initial": initial}, False, stock=True, ordered=True
                )

    def test_stockout_tail(self):
        """Reconstruct p99, throughput and rejected tail identities from paired raw attempts."""
        order_batching.replay(PROBE, order_batching.STOCK_PROTOTYPE)
        for name, runs in (
            ("baseline", order_batching.SPEC_COMPARISONS["native"]),
            ("combined", order_batching.ORDERED_RUNS),
        ):
            p99, later, throughput = [], [], []
            first = rejected = 0
            for study in runs:
                order_batching.replay(PROBE, study)
                folder = PROBE / study.folder / "validated"
                for data in read_trials(folder, study.trials).values():
                    pairs = {
                        (r["round"], r["arm"]): r
                        for r in data["samples"]
                        if r["scenario"] == "limited-last"
                    }
                    for i in range(data["rounds"]):
                        sdk, ef = pairs[i, "sdk"], pairs[i, "ef"]
                        # Nearest rank at both 128 and 120 attempts is the second slowest.
                        ticks = sdk["ticks"]
                        tail = sorted(ticks)[-2]
                        first += ticks.index(tail) < 8
                        rejected += not sdk["placed"][ticks.index(tail)]
                        p99.append(tail / sorted(ef["ticks"])[-2])
                        later.append(
                            sorted(ticks[8:])[-2] / sorted(ef["ticks"][8:])[-2]
                        )
                        throughput.append(ef["elapsed"] / sdk["elapsed"])
            report = order_batching.stock_tail_report(PROBE, runs)
            self.assertEqual(
                report, read_json(PROBE / order_batching.STOCK_TAIL / f"{name}.json")
            )
            case = report["cases"]["limited-last"]
            sensitivity = case["sensitivity"]
            self.assertEqual(sensitivity["firstWaveTails"]["sdk"], first)
            self.assertEqual(sensitivity["rejectedTails"]["sdk"], rejected)
            self.assertAlmostEqual(case["sdkOver"]["ef"]["p99Us"]["ratio"], median(p99))
            self.assertAlmostEqual(
                sensitivity["sdkOver"]["ef"]["laterP99Us"]["pairedRatio"], median(later)
            )
            self.assertAlmostEqual(
                case["sdkOver"]["ef"]["ordersPerSecond"]["ratio"], median(throughput)
            )

    def test_reset_plan_snapshots(self):
        """Recompute first-wave costs and reject the wrong reset, SQL policy or snapshot."""
        for study, orders in (
            (order_batching.TAIL_PLANS, 27648),
            (order_batching.TAIL_CLOCKS, 41472),
        ):
            report = order_batching.replay(PROBE, study)["validated"]
            self.assertEqual(report["orders"], orders)
        folder = PROBE / study.folder / "validated"
        data = read_trials(folder, ("first",))["first"]
        row = next(r for r in data["samples"] if r["arm"] == "sdk")
        stats = order_multi.plan_metrics(row, True)
        first = row["initial"][-1]
        self.assertAlmostEqual(stats["planningUs"], 1000 * first["planningMs"] / 8)
        self.assertAlmostEqual(
            stats["laterExecutionUs"],
            1000 * (row["statements"][-1]["executionMs"] - first["executionMs"]) / 120,
        )
        with self.assertRaises(ValueError):
            order_multi.plan_metrics(row, False)
        for change in (
            {"calls": 7},
            {"executionMs": row["statements"][-1]["executionMs"] + 1},
            {"plans": -1},
        ):
            damaged = [*row["initial"][:-1], first | change]
            with self.subTest(change=change), self.assertRaises(ValueError):
                order_multi.plan_metrics(row | {"initial": damaged}, True)
        row["reset"] = "other"
        with self.assertRaisesRegex(ValueError, "reset"):
            list(order_multi.checked(data, 0, study.strategies, study.two_line))

    def test_paired_wave_lengths(self):
        """Rank every order including wave one and reject a partial final wave."""
        study = order_batching.TAIL_LENGTH
        report = order_batching.replay(PROBE, study)["validated"]
        self.assertEqual(report["orders"], 82944)
        other = order_batching.TAIL_LENGTH_REVERSED
        self.assertEqual(
            order_batching.replay(PROBE, other)["validated"]["orders"], 82944
        )
        rows = order_batching.rotation_rows(PROBE, (study, other))
        combined = order_batching.length_summary(rows, study.strategies)
        self.assertEqual(combined, read_json(PROBE / "popular-tail/lengths.json"))
        folder = PROBE / study.folder / "validated"
        data = read_trials(folder, ("first",))["first"]
        row = next(r for r in data["samples"] if r["verified"] == 1024)
        # Nearest rank 1014 of 1024 is the eleventh slowest request.
        metrics = order_multi.check_batch(
            row,
            ("hot-last", 8, 8),
            0,
            row["round"],
            data["frequency"],
            bounded=True,
            count=1024,
        )
        self.assertEqual(metrics["p99Us"], sorted(row["ticks"])[-11] / 1000)
        row["ticks"].pop()
        with self.assertRaises(ValueError):
            list(order_multi.checked(data, 0, study.strategies, study.two_line))

    def test_popular_tail_rotations(self):
        """Verify each raw schedule before comparing full and post-reset wave scores."""
        m = order_batching
        matched = (m.TAIL_MATCHED, m.TAIL_REVERSED)
        for name, studies in (
            ("baseline", (m.POPULAR_NATIVE, m.POPULAR_NATIVE_REVERSED)),
            ("delete", (m.TAIL_DELETE,)),
            ("matched", matched),
            ("pooled", (*matched, m.TAIL_REPEAT_REVERSED, m.TAIL_REPEAT)),
            ("candidate", (m.TAIL_CANDIDATE, m.TAIL_CANDIDATE_REVERSED)),
        ):
            with self.subTest(name=name):
                for study in studies:
                    summary = m.replay(PROBE, study)["validated"]
                    self.assertEqual(summary["orders"], 55296)
                    self.assertEqual(summary["attempts"], summary["orders"])
                result = m.wave_report(PROBE, studies)
                if name not in ("baseline", "delete"):
                    result["comparison"] = m.pipeline_comparison(
                        PROBE, studies[:2], repeats=studies[2:]
                    )
                self.assertEqual(result, read_json(PROBE / f"popular-tail/{name}.json"))
        with self.assertRaises(ValueError):
            m.wave_report(PROBE, (m.POPULAR_NATIVE, m.TAIL_CANDIDATE))

    def test_popular_profile(self):
        """Require one first grant per wave and charge evaluation to the correct phase."""
        for study in (order_batching.POPULAR_INITIAL, order_batching.POPULAR_PROFILE):
            report = order_batching.replay(PROBE, study)["validated"]
            self.assertEqual(report["orders"], 13824)
        folder = PROBE / order_batching.POPULAR_PROFILE.folder / "validated"
        data = read_trials(folder, ("first",))["first"]
        row = next(r for r in data["samples"] if r["arm"] == "sdk")
        metrics = order_multi.popular_metrics(row, matched=True)
        self.assertAlmostEqual(
            metrics["popularUs"],
            sum(x["toWriteUs"] + x["toCommitUs"] for x in row["server"]) / 128,
        )
        self.assertGreater(metrics["previews"], 0)
        for field, change in (
            ("creation", {"count": 3}),
            ("creation", {"preview": 1, "project": row["client"][0]["betweenLocks"]}),
            ("creation", {"preview": 0, "decide": row["client"][0]["prepare"]}),
            (
                "server",
                {"handoffUs": 1 if row["server"][0]["handoffUs"] is None else None},
            ),
        ):
            values = [row[field][0] | change, *row[field][1:]]
            with self.subTest(change=change), self.assertRaises(ValueError):
                order_multi.popular_metrics(row | {field: values}, matched=True)

    def test_popular_rotations(self):
        """Rebuild the same-binary comparison from each measured wave schedule."""
        studies = (order_batching.POPULAR, order_batching.POPULAR_REVERSED)
        ratios = []
        for study in studies:
            report = order_batching.replay(PROBE, study)["validated"]
            self.assertEqual(report["orders"], 55296)
            self.assertEqual(report["attempts"], report["orders"])
            for data in read_trials(
                PROBE / study.folder / "validated", study.trials
            ).values():
                elapsed = {
                    (r["round"], r["arm"]): r["elapsed"]
                    for r in data["samples"]
                    if r["scenario"] == "hot-last"
                }
                ratios.extend(
                    elapsed[i, "batched"] / elapsed[i, "sdk"] for i in range(12)
                )
        result = order_batching.pipeline_comparison(PROBE, studies)
        self.assertEqual(result, read_json(PROBE / "popular/combined.json"))
        effect = result["cases"]["hot-last"]["sdkOver"]["batched"]["ordersPerSecond"]
        self.assertEqual(effect["pairs"], 72)
        self.assertAlmostEqual(effect["ratio"], median(ratios))

    def test_popular_repeats(self):
        """Reject swapped repeat groups and pool only fresh trials from the original builds."""
        originals = (order_batching.POPULAR, order_batching.POPULAR_REVERSED)
        repeats = (
            order_batching.POPULAR_REPEAT_REVERSED,
            order_batching.POPULAR_REPEAT,
        )
        for study in repeats:
            report = order_batching.replay(PROBE, study)["validated"]
            self.assertEqual(report["attempts"], report["orders"])
        with self.assertRaises(ValueError):
            order_batching.pipeline_comparison(PROBE, originals, repeats=repeats[::-1])
        report = order_batching.pipeline_comparison(PROBE, originals, repeats=repeats)
        self.assertEqual(report, read_json(PROBE / "popular/pooled.json"))
        self.assertEqual(
            report["cases"]["hot-last"]["sdkOver"]["batched"]["ordersPerSecond"][
                "pairs"
            ],
            144,
        )

    def test_popular_native(self):
        """Replay unmodified SDK binaries with exactly the previous workload and controls."""
        studies = (
            order_batching.POPULAR_NATIVE,
            order_batching.POPULAR_NATIVE_REVERSED,
        )
        previous = (order_batching.OVERLAP, order_batching.OVERLAP_REVERSED)
        for study, before in zip(studies, previous, strict=True):
            self.assertFalse(study.sdk_patches)
            self.assertEqual(study.overlays, before.overlays)
            self.assertEqual(study.strategies, before.strategies)
            report = order_batching.replay(PROBE, study)["validated"]
            self.assertEqual(report["attempts"], 55296)
            self.assertEqual(report["orders"], 55296)
        self.assertEqual(
            order_batching.pipeline_comparison(PROBE, studies),
            read_json(PROBE / "popular/plain.json"),
        )

    def test_overlap_rotations(self):
        """Rebuild both schedules and independently pair the lock orders within each round."""
        studies = (order_batching.OVERLAP, order_batching.OVERLAP_REVERSED)
        ratios = []
        for study in studies:
            report = order_batching.replay(PROBE, study)["validated"]
            self.assertEqual(report["orders"], 55296)
            self.assertEqual(report["attempts"], report["orders"])
            folder = PROBE / study.folder / "validated"
            for data in read_trials(folder, study.trials).values():
                elapsed = {
                    (r["round"], r["scenario"]): r["elapsed"]
                    for r in data["samples"]
                    if r["arm"] == "sdk"
                }
                # With equal completed counts, throughput is inverse elapsed time.
                for i in range(12):
                    ratios.append(elapsed[i, "hot-first"] / elapsed[i, "hot-last"])
        result = order_batching.pipeline_comparison(PROBE, studies)
        self.assertEqual(result, read_json(PROBE / "overlap/combined.json"))
        effect = result["hotLastOverFirst"]["sdk"]["ordersPerSecond"]
        self.assertEqual(effect["pairs"], 72)
        self.assertAlmostEqual(effect["ratio"], median(ratios))
        self.assertEqual(effect["wins"], sum(x > 1 for x in ratios))

    def test_post_write_clocks(self):
        """Keep the same request for every p99 interval and reject damaged timings."""
        for study in (order_batching.FINISH_INITIAL, order_batching.FINISH_PROFILE):
            report = order_batching.replay(PROBE, study)["validated"]
            self.assertEqual(report["orders"], 9216)
        data = read_trials(PROBE / "finish/profile/validated", ("first",))["first"]
        row = next(r for r in data["samples"] if r["arm"] == "sdk")
        metrics = order_multi.finish_metrics(row)
        # Nearest-rank p99 for 128 requests is the second-slowest request.
        tail = row["ticks"].index(sorted(row["ticks"])[-2])
        phases = row["stages"][tail]["ns"]
        actual = metrics["p99RequestUs"]
        self.assertEqual(actual["request"], row["ticks"][tail] / 1000)
        self.assertEqual(
            actual["finish"],
            (sum(phases.values()) - phases["write"] - phases["commit"]) / 1000,
        )
        self.assertEqual(
            actual["arguments"], (phases["subject"] + phases["input"]) / 1000
        )
        for change in (
            {"operations": 3},
            {"ns": phases | {"input": -1}},
            {"ns": phases | {"commit": row["ticks"][tail]}},
            {"ns": {k: v for k, v in phases.items() if k != "trace"}},
        ):
            stages = row["stages"].copy()
            stages[tail] = stages[tail] | change
            with self.subTest(change=change), self.assertRaises(ValueError):
                order_multi.finish_metrics(row | {"stages": stages})

    def test_leaf_rotations(self):
        """Replay the two directions and reject cross-revision comparisons."""
        studies = (order_batching.LEAF, order_batching.LEAF_REVERSED)
        for study in studies:
            report = order_batching.replay(PROBE, study)["validated"]
            self.assertEqual(report["orders"], 55296)
            self.assertEqual(
                report["attempts"],
                55296 + sum(report["cases"]["opposed"]["deadlocks"].values()),
            )
        result = order_batching.pipeline_comparison(PROBE, studies)
        self.assertEqual(result, read_json(PROBE / "finish/ordered.json"))
        self.assertEqual(result["sdkOver"]["batched"]["ordersPerSecond"]["pairs"], 72)
        with self.assertRaisesRegex(ValueError, "Mismatched pipeline"):
            order_batching.pipeline_comparison(
                PROBE, (studies[0], order_batching.SELECTIVE_REVERSED)
            )

    def test_lock_diagnostics(self):
        """Check both profiles and reject missing, misordered or misattributed samples."""
        for study in (order_batching.LOCK_PROFILE, order_batching.SELECTIVE_PROFILE):
            result = order_batching.replay(PROBE, study)["validated"]
            self.assertEqual(result["orders"], 13824)
        folder = PROBE / "lock-time/profile/validated"
        data = read_trials(folder, ("first",))["first"]
        row = next(r for r in data["samples"] if r["arm"] == "sdk")
        metrics = order_multi.lock_metrics(row, selective=True)
        self.assertAlmostEqual(
            metrics["heldUs"],
            sum(
                sample["secondLockUs"] + sample["toWriteUs"] + sample["toCommitUs"]
                for sample in row["server"]
            )
            / 128,
        )
        with self.assertRaisesRegex(ValueError, "insert policy"):
            order_multi.lock_metrics(row, selective=False)
        for field, change in (
            ("server", {"id": "o1"}),
            ("server", {"toWriteUs": -1}),
            ("client", {"commit": row["ticks"][0]}),
            ("statements", {"rows": 0}),
        ):
            items = row[field].copy()
            items[0] = items[0] | change
            with (
                self.subTest(field=field, change=change),
                self.assertRaises(ValueError),
            ):
                order_multi.lock_metrics(row | {field: items}, selective=True)

    def test_selective_orders(self):
        """Require both clean rotations and reproduce the paired shared-pair result."""
        for study in (order_batching.SELECTIVE, order_batching.SELECTIVE_REVERSED):
            report = order_batching.replay(PROBE, study)["validated"]
            self.assertEqual(report["orders"], 55296)
            self.assertEqual(
                report["attempts"],
                55296 + sum(report["cases"]["opposed"]["deadlocks"].values()),
            )
        combined = order_batching.pipeline_comparison(
            PROBE, (order_batching.SELECTIVE, order_batching.SELECTIVE_REVERSED)
        )
        self.assertEqual(combined, read_json(PROBE / "lock-time/ordered.json"))
        self.assertEqual(combined["orders"], 36864)
        self.assertEqual(combined["sdkOver"]["batched"]["ordersPerSecond"]["pairs"], 72)

    def test_pipelined_orders(self):
        """Verify both run orders independently, including every deadlock abort."""
        for study in (order_batching.PIPELINED, order_batching.PIPELINE_REVERSED):
            result = order_batching.replay(PROBE, study)["validated"]
            self.assertEqual(result["orders"], 55296)
            cases = result["cases"]
            self.assertEqual(
                result["attempts"], 55296 + sum(cases["opposed"]["deadlocks"].values())
            )
            for case in ("ordered", "disjoint"):
                self.assertFalse(any(cases[case]["deadlocks"].values()))
            self.assertEqual(
                cases["ordered"]["batchedOverEf"]["ordersPerSecond"]["pairs"], 36
            )
            self.assertEqual(
                cases["ordered"]["sdkOver"]["batched"]["p99Us"]["pairs"], 36
            )

    def test_ordered_pipeline_comparison(self):
        """Pool all six ordered trials using the same verified schedules as the individual reports."""
        result = order_batching.pipeline_comparison(PROBE)
        self.assertEqual(result, read_json(PROBE / "multi-pipeline/ordered.json"))
        self.assertEqual(result["orders"], 36864)
        self.assertEqual(result["sdkOver"]["batched"]["ordersPerSecond"]["pairs"], 72)

    def test_pipeline_profile_verifies_update_before_lock(self):
        """Reject reversing the two statements even though the command count stays fixed."""
        profile = order_batching.replay(PROBE, order_batching.PIPELINE_PROFILE)[
            "validated"
        ]
        self.assertEqual(profile["orders"], 18432)
        folder = PROBE / "multi-pipeline/profile/validated"
        data = read_trials(folder, ("first",))["first"]
        row = next(r for r in data["samples"] if r["arm"] == "sdk")
        sql = read_json(PROBE / "multi-writes/statements.json")
        commands = data["commands"].copy()
        commands[commands.index(sql["update"] + ";\n" + sql["lock"])] = (
            sql["lock"] + ";\n" + sql["update"]
        )
        with self.assertRaisesRegex(ValueError, "Npgsql command"):
            order_multi.phases(
                row, commands, sql, order_multi.Schedule.PIPELINE_PROFILE
            )

    def test_overlay_hashes_survive_repeated_names(self):
        """Require each same-named overlay to contribute to the archived source hashes."""
        study = order_batching.PIPELINE_PROFILE
        files = order_batching.inputs_for(PROBE, study)
        sources = order_batching.matrix.sources(PROBE / "matrix", files)
        self.assertNotEqual(
            sources["profile.patch"], sources["multi-pipeline/profile.patch"]
        )
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            order_batching.matrix.sources(
                PROBE / "matrix", (*files, PROBE / "multi-pipeline/profile.patch")
            )

    def test_projected_write_trials(self):
        """Replay both timing profiles and pair the uninstrumented controls in all 36 rounds."""
        for study in (order_batching.MULTI_BEFORE, order_batching.MULTI_AFTER):
            profile = order_batching.replay(PROBE, study)["validated"]
            self.assertEqual(profile["orders"], 13824)
            self.assertEqual(set(profile["sdkMinusEfUs"]), set(order_multi.PHASES))
        report = order_batching.replay(PROBE, order_batching.MULTI_WRITES)["validated"]
        self.assertEqual(report["orders"], 55296)
        for name, case in report["cases"].items():
            self.assertEqual(case["serialOverEf"]["ordersPerSecond"]["pairs"], 36)
            self.assertEqual(case["sdkOver"]["serial"]["ordersPerSecond"]["pairs"], 36)
            if name != "opposed":
                self.assertFalse(any(case["deadlocks"].values()))
        opposed = report["cases"]["opposed"]
        self.assertEqual(
            report["attempts"], report["orders"] + sum(opposed["deadlocks"].values())
        )
        self.assertEqual(sum(opposed["repeatVictims"].values()), 2)

    def test_write_profile_needs_both_locks_and_exact_sql(self):
        """Reject a swapped command, missing second read, or duration exceeding request time."""
        folder = PROBE / "multi-writes"
        data = read_trials(folder / "after/validated", ("first",))["first"]
        row = next(r for r in data["samples"] if r["arm"] == "sdk")
        sql = read_json(folder / "statements.json")
        calls = row["calls"][0]
        for bad in (
            calls[:2] + calls[3:],
            [calls[1], calls[0], *calls[2:]],
            [calls[0] | {"ns": row["ticks"][0]}, *calls[1:]],
        ):
            with self.assertRaises(ValueError):
                order_multi.phases(
                    row | {"calls": [bad, *row["calls"][1:]]},
                    data["commands"],
                    sql,
                    order_multi.Schedule.AFTER,
                )

    def test_repeated_victim_requires_separate_postgres_abort(self):
        """Every extra retry must follow a distinct deadlock and respect the three-retry cap."""
        data = read_trials(PROBE / "multi-writes/matched/validated", ("first",))[
            "first"
        ]
        row = next(r for r in data["samples"] if any(r["retryErrors"]))
        victim = row["retries"].index(2)
        for errors, retries in ((None, 2), (["40001"], 2), (["40P01"] * 3, 4)):
            changed = row | {
                "retries": row["retries"].copy(),
                "retryErrors": row["retryErrors"].copy(),
            }
            changed["retries"][victim] = retries
            changed["retryErrors"][victim] = errors
            with self.assertRaises(ValueError):
                order_multi.check_batch(
                    changed,
                    ("opposed", 8, 4),
                    0,
                    row["round"],
                    data["frequency"],
                    bounded=True,
                )

    def test_stock_races(self):
        """Verify complete concurrency studies and count actual retries across all arms."""
        for study in (order_batching.STOCK_RACES, order_batching.ROTATED_RACES):
            result = order_batching.replay(PROBE, study)["validated"]
            self.assertEqual(result["orders"], 73728)
            retries = 0
            for name, count in {
                "last": 1,
                "scarce": 4,
                "duplicates": 2,
                "conflicts": 1,
            }.items():
                case = result["cases"][name]
                self.assertEqual(case["sdkOver"]["commit"]["p99Us"]["pairs"], 36)
                for stats in case["race"].values():
                    self.assertEqual(stats["waves"], 576)
                    self.assertEqual(
                        sum(stats["ordersByQuantity"].values()), count * 576
                    )
                    self.assertLessEqual(stats["maxRetriesPerRequest"], count - 1)
                    if name in ("last", "conflicts"):
                        self.assertEqual(stats["retries"], 0)
                    retries += stats["retries"]
            self.assertEqual(result["attempts"], 73728 + retries)

    def test_reject_impossible_stock_races(self):
        """Reject corrupt winner chains, stale refreshes, evidence and wave timestamps."""
        sample = read_trials(PROBE / "races/validated", ("first",))["first"]["samples"]
        row = next(r for r in sample if r["name"] == "scarce" and r["arm"] == "sdk")
        examples = order_batching.expected_examples()

        def verify():
            """Validate a single measured batch after each targeted mutation."""
            order_races.check(row, examples, order_races.Launch.FIXED, evidence=True)

        verify()
        winners = [
            h["attempts"][-1]
            for h in row["histories"][:8]
            if h["attempts"][-1]["outcome"] == "Placed"
        ]
        self.assertEqual(sorted(a["read"]["Revision"] for a in winners), [0, 1, 2, 3])
        first = winners[0]["read"]
        retry = next(h["attempts"] for h in row["histories"] if len(h["attempts"]) > 1)
        for obj, key, changed in (
            (first, "Revision", winners[1]["read"]["Revision"]),
            (first, "Available", -1),
            (retry[1], "read", retry[0]["read"]),
            (retry[0]["record"], "Outcome", "Placed"),
            (retry[0]["record"], "Events", []),
            (row["starts"], 0, row["elapsed"]),
            (row["retries"], 0, row["retries"][0] + 1),
        ):
            with self.subTest(key=key):
                original = obj[key]
                obj[key] = changed
                with self.assertRaises(ValueError):
                    verify()
                obj[key] = original

    def test_duplicate_outcomes_depend_on_the_actual_winner(self):
        """Swapping replay and conflict keeps totals but violates quantity precedence."""
        sample = read_trials(PROBE / "races/validated", ("first",))["first"]["samples"]
        row = next(
            r for r in sample if r["name"] == "conflicts" and r["arm"] == "csharp"
        )
        finals = [h["attempts"][-1] for h in row["histories"][:8]]
        replay = next(a for a in finals if a["outcome"] == "Replay")
        conflict = next(a for a in finals if a["outcome"] == "Conflict")
        replay["outcome"], conflict["outcome"] = "Conflict", "Replay"
        with self.assertRaisesRegex(ValueError, "Impossible race decision"):
            order_races.check(
                row,
                order_batching.expected_examples(),
                order_races.Launch.FIXED,
                evidence=False,
            )

    def test_mixed_schedules(self):
        """Require complete attempts and the same SQL and fixture across both rotations."""
        for study in (
            order_batching.MIXED,
            order_batching.MIXED_ROTATED,
            order_batching.MIXED_END,
        ):
            report = order_batching.replay(PROBE, study)["validated"]
            self.assertEqual((report["orders"], report["attempts"]), (36864, 41472))
            self.assertEqual(set(report["cases"]), {"single", "parallel"})
            for case in report["cases"].values():
                paths = case["pathP50Us"]
                self.assertEqual(
                    set(paths),
                    {"Placed", "Missing", "Conflict", "Stale", "Rejected", "Replay"},
                )
                for stats in paths.values():
                    self.assertEqual(stats["pairs"], 36)
                    self.assertEqual(len(stats["trialRatios"]), 3)
            trial = read_trials(PROBE / study.folder / "validated", ("first",))["first"]
            original = read_trials(PROBE / "traversal/expanded", ("first",))["first"]
            self.assertEqual(trial["commands"], original["commands"])
            self.assertEqual(trial["examples"], original["examples"])
            row = trial["samples"][0]
            self.assertEqual(row["results"].count("Placed"), 64)
            self.assertEqual(sum(row["retries"]), 16)
            self.assertEqual(row["records"][5]["Outcome"], "Stale")
            self.assertEqual(row["records"][128]["Before"]["Revision"], 1)
            self.assertEqual(row["records"][128]["Outcome"], "Placed")
            costs = next(order_batching.checked(trial, 0, True, study))[1]["sdk"]
            self.assertEqual(costs["Stale"], median(row["ticks"][5::8]) / 1000)
            if study == order_batching.MIXED_END:
                commit = next(
                    sample for sample in trial["samples"] if sample["arm"] == "domain"
                )
                self.assertEqual(commit["records"], row["records"])
                self.assertEqual(
                    report["cases"]["parallel"]["efCommitOverRollback"]["Conflict"][
                        "pairs"
                    ],
                    36,
                )
            if study != order_batching.MIXED:
                for slot in range(1, 5):
                    self.assertEqual(
                        Counter(row["results"][slot:128:8]),
                        {"Replay": 4, "Conflict": 4, "Missing": 4, "Rejected": 4},
                    )

    def test_mixed_rejects_corrupt_attempts(self):
        """Fail on a missing retry, fabricated result, changed request or incomplete history."""
        study = order_batching.MIXED
        data = read_trials(PROBE / study.folder / "validated", ("first",))["first"]
        row = data["samples"][0]
        for key, index, broken in (
            ("retries", 5, 0),
            ("inputs", 128, row["inputs"][5]),
            ("results", 2, "Replay"),
            ("records", 1, {**row["records"][1], "Prior": None}),
            ("records", 5, {**row["records"][5], "Events": []}),
            ("records", 128, {**row["records"][128], "Submit": 1}),
        ):
            with self.subTest(key=key, index=index):
                previous = row[key][index]
                row[key][index] = broken
                with self.assertRaisesRegex(ValueError, "mixed placement"):
                    next(order_batching.checked(data, 0, True, study))
                row[key][index] = previous

    def test_variability_keeps_all_orders_and_controls(self):
        """Recompute the balanced 512-order comparison and the short first window."""
        study = order_batching.VARIABILITY
        report = order_batching.replay(PROBE, study)["profile"]
        self.assertEqual(report["orders"], 147456)
        self.assertEqual(set(report["sdkOver"]), {"previous", "repeat", "evidence"})
        for control in report["sdkOver"].values():
            self.assertEqual(control["p99Us"]["pairs"], 72)
            self.assertEqual(len(control["p99Us"]["trialRatios"]), 6)
            self.assertEqual(len(control["pooledP99Ratios"]), 6)
        data = read_trials(PROBE / study.folder / "profile", ("first",))["first"]
        row = data["samples"][0]
        costs = next(order_batching.checked(data, 0, True, study))[1]["sdk"]
        self.assertEqual(costs["firstWindowUs"], sorted(row["ticks"][:128])[-2] / 1000)
        self.assertEqual(costs["p99Us"], sorted(row["ticks"])[-6] / 1000)
        adjusted = [t - c for t, c in zip(row["ticks"], row["checkNs"], strict=True)]
        self.assertEqual(costs["withoutCheckUs"], sorted(adjusted)[-6] / 1000)
        rank = sorted(range(512), key=row["ticks"].__getitem__)[-6]
        self.assertEqual(
            costs["commitExcessUs"],
            (row["commitNs"][rank] - median(row["commitNs"])) / 1000,
        )
        for arm in ("repeat", "previous"):
            item = next(sample for sample in data["samples"] if sample["arm"] == arm)
            item["verified"] -= 1
            with self.assertRaisesRegex(ValueError, "Incomplete execution evidence"):
                list(order_batching.checked(data, 0, True, study))
            item["verified"] += 1

    def test_trace_view_repeat(self):
        """Require a distinct, matching rerun and a pooled set of paired rounds."""
        self.check_evidence_rerun(order_batching.TRACE_REPEAT, "traversal")
        for schedule in ("ordinary", "expanded"):
            report = read_json(PROBE / "traversal-repeat" / schedule / "summary.json")
            combined = report["sensitivity"]["combined"]
            self.assertEqual(combined["skip0"]["pairs"], 72)
            self.assertEqual(len(combined["skip0"]["pooledTrialRatios"]), 6)
            self.assertEqual(len(combined["skip8"]["pooledTrialRatios"]), 6)

    def test_placement_allocation_budget(self):
        """Check that a slower EF control cannot hide a loss of allocation savings."""
        reports = order_batching.replay(PROBE, order_batching.TRACE_VIEW)
        order_budgets.check(reports)
        old = order_batching.replay(PROBE, order_batching.PREPARED_EVIDENCE)
        with self.assertRaisesRegex(SystemExit, "expanded/single allocated"):
            order_budgets.check(old)
        reports["ordinary"]["cases"]["parallel"]["medians"]["sdk"]["bytes"] = 28001
        with self.assertRaisesRegex(SystemExit, "ordinary/parallel allocated"):
            order_budgets.check(reports)

    def test_placement_timing_budgets(self):
        """One outlier is insufficient, but a persistent shift in either direction fails."""
        reports = order_batching.replay(PROBE, order_batching.TRACE_VIEW)
        control = reports["expanded"]["cases"]["single"]["sdkOver"]["evidence"]
        for metric, limit, bad in (
            ("cpuUs", 1.05, 1.06),
            ("ordersPerSecond", 0.95, 0.94),
            ("p99Us", 1.25, 1.26),
        ):
            with self.subTest(metric=metric):
                sample = control[metric]
                sample["trialRatios"] = [limit, limit, bad]
                order_budgets.check(reports)
                sample["trialRatios"] = [bad] * 3
                with self.assertRaisesRegex(SystemExit, metric):
                    order_budgets.check(reports)
                sample["trialRatios"] = [limit] * 3
        control["bytes"]["ratio"] = 0.401
        with self.assertRaisesRegex(SystemExit, "bytes SDK/EF"):
            order_budgets.check(reports)

    def test_placement_budgets_reject_missing_data(self):
        """Fail closed on missing schedules, workloads, partial trials and invalid clocks."""
        reports = order_batching.replay(PROBE, order_batching.TRACE_VIEW)
        with self.assertRaisesRegex(ValueError, "schedules"):
            order_budgets.check({"ordinary": reports["ordinary"]})
        cases = reports["expanded"]["cases"]
        costs = cases["contended"]["sdkOver"]["evidence"]["cpuUs"]
        for ratios in ([1, 1], [1, 1, float("nan")], [1, 0, 1]):
            costs["trialRatios"] = ratios
            with self.assertRaises(ValueError):
                order_budgets.check(reports)
        del cases["contended"]
        with self.assertRaisesRegex(ValueError, "workloads"):
            order_budgets.check(reports)

    def test_single_client_crossover(self):
        """Require complete native trials with two adjacent pairs and two same-store controls per round."""
        reports = order_batching.replay(PROBE, order_batching.SINGLE_TAIL)
        for report in reports.values():
            self.assertEqual(report["orders"], 36864)
            for control in report["arms"].values():
                self.assertEqual(control["firstOverSecond"]["pairs"], 72)
            self.assertEqual(len(report["pooledTrialRatios"]), 6)
            for metric in report["sdkOverEvidence"].values():
                self.assertEqual(metric["pairs"], 144)
                self.assertEqual(len(metric["trialRatios"]), 6)

    def test_single_client_stage_boundaries(self):
        """Attribute stages to the second-slowest request and reject clock or layout drift."""
        study = order_batching.SINGLE_TAIL
        data = read_trials(PROBE / study.folder / "ordinary", ("first",))["first"]
        rows = data["samples"]
        row = rows[0]
        index = sorted(range(128), key=row["ticks"].__getitem__)[-2]
        clocks = order_batching.stage_costs(row, False)
        self.assertEqual(clocks["tailIndex"], index)
        self.assertEqual(clocks["commitNs"], row["commitNs"][index])
        for key, value in (
            ("stockNs", []),
            ("checkNs", [1] * 128),
            ("commitNs", row["ticks"]),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                order_batching.stage_costs({**row, key: value}, False)
        rows[2], rows[3] = rows[3], rows[2]
        with self.assertRaisesRegex(ValueError, "placement order"):
            list(order_batching.checked(data, 0, False, study))

    def test_uninstrumented_repeat(self):
        """Keep all requests in headline p99 and detect a recycled measurement."""
        reports = order_batching.replay(PROBE, order_batching.EF_REPEAT)
        self.assertEqual(sum(item["orders"] for item in reports.values()), 110592)
        for report in reports.values():
            self.assertEqual(report["sensitivity"]["combined"]["skip0"]["pairs"], 72)
            actual = report["cases"]["single"]["sdkOver"]["evidence"]["p99Us"]
            # The sensitivity uses raw ticks while headline latency uses microseconds.
            self.assertAlmostEqual(
                report["sensitivity"]["repeat"]["skip0"]["pairedRatio"],
                actual["ratio"],
                places=14,
            )
        inputs = read_json(PROBE / "ef-evidence/ordinary/inputs.json")
        with self.assertRaisesRegex(ValueError, "Reused original"):
            order_batching.repeat_tails(PROBE, inputs, {}, False)
        with self.assertRaisesRegex(ValueError, "Changed repeat build"):
            order_batching.repeat_tails(PROBE, {**inputs, "binaries": {}}, {}, False)

    def test_execution_evidence(self):
        """Verify paired costs, retained result counts and unchanged commands across schedules."""
        study = order_batching.EF_EVIDENCE
        reports = order_batching.replay(PROBE, study)
        self.assertEqual(sum(item["orders"] for item in reports.values()), 110592)
        verified = Counter()
        for name, report in reports.items():
            previous = read_trials(PROBE / "domain" / name)
            for trial, data in read_trials(PROBE / study.folder / name).items():
                for arm in ("sdk", "domain", "csharp"):
                    self.assertEqual(
                        data["commands"][arm], previous[trial]["commands"][arm]
                    )
                self.assertEqual(
                    data["commands"]["domain"], data["commands"]["evidence"]
                )
                for row in data["samples"]:
                    verified[row["arm"]] += row["verified"]
            for case in report["cases"].values():
                for effect in (case["sdkOver"]["evidence"], case["evidenceOverDomain"]):
                    self.assertEqual(effect["bytes"]["pairs"], 36)
                    self.assertEqual(len(effect["ordersPerSecond"]["trialRatios"]), 3)
        self.assertEqual(verified, Counter(sdk=27648, evidence=27648))

    def test_matching_but_wrong_evidence(self):
        """Reject identical errors on both sides, including staged effects after rollback."""
        study = order_batching.EF_EVIDENCE
        data = read_trials(PROBE / study.folder / "ordinary", ("first",))["first"]
        for name, key, wrong in (
            ("exact-stock", "Attempt", "other"),
            ("initial-order", "Events", ["Enter", "Terminal"]),
            ("initial-order", "Submit", 1),
            ("event-collision", "Enqueue", True),
            ("hold-collision", "Failure", None),
            ("other-sku", "Prior", None),
        ):
            with self.subTest(name=name, key=key):
                examples = {}
                for arm, paths in data["examples"].items():
                    case = paths[name]
                    changed = {**case["Execution"], key: wrong}
                    examples[arm] = {**paths, name: {**case, "Execution": changed}}
                with self.assertRaisesRegex(ValueError, "execution evidence"):
                    list(
                        order_batching.checked(
                            {**data, "examples": examples}, 0, False, study
                        )
                    )

        for paths in data["examples"].values():
            paths["hold-collision"]["After"]["Available"] = 2
        with self.assertRaisesRegex(ValueError, "rollback state"):
            list(order_batching.checked(data, 0, False, study))

    def test_evidence_requires_every_order(self):
        """Reject a dropped result even if the batch still has all latency samples."""
        study = order_batching.EF_EVIDENCE
        data = read_trials(PROBE / study.folder / "ordinary", ("first",))["first"]
        for row in data["samples"][:4]:
            row["verified"] += 1
            with self.assertRaisesRegex(ValueError, "Incomplete execution evidence"):
                list(order_batching.checked(data, 0, False, study))
            row["verified"] -= 1

    def test_domain_placement(self):
        """Replay the four-arm schedules and compare SQL to the previous stock controls."""
        study = order_batching.DOMAIN
        reports = order_batching.replay(PROBE, study)
        self.assertEqual(sum(item["orders"] for item in reports.values()), 110592)
        for name, report in reports.items():
            previous = read_trials(PROBE / "process-prefix" / name)
            trials = read_trials(PROBE / study.folder / name)
            for trial, data in trials.items():
                for arm in ("sdk", "ef", "csharp"):
                    with self.subTest(name=name, trial=trial, arm=arm):
                        self.assertEqual(
                            data["commands"][arm], previous[trial]["commands"][arm]
                        )
                self.assertEqual(data["commands"]["domain"], data["commands"]["ef"])
            for case in report["cases"].values():
                for effect in (case["sdkOver"]["domain"], case["domainOverEf"]):
                    self.assertEqual(effect["bytes"]["pairs"], 36)
                    self.assertEqual(len(effect["ordersPerSecond"]["trialRatios"]), 3)

    def test_domain_rejects_incomplete_or_changed_validation(self):
        """Catch rule drift, missing checks and changed SQL at the same dispatch count."""
        data = read_trials(PROBE / "domain/ordinary", ("first",))["first"]
        study = order_batching.DOMAIN
        for arm, key in (
            ("domain", "blank-sku"),
            ("domain", "foreign-tenant"),
            ("sdk", "replay-before-debit"),
            ("ef", "hold-collision"),
            ("csharp", "negative-before-stale"),
        ):
            rules = data["rules"]
            changed = {**rules[arm], key: "Stale"}
            broken = {**data, "rules": {**rules, arm: changed}}
            with self.subTest(arm=arm, key=key):
                with self.assertRaisesRegex(ValueError, "rule outcomes"):
                    list(order_batching.checked(broken, 0, False, study))
                del changed[key]
                with self.assertRaisesRegex(ValueError, "rule outcomes"):
                    list(order_batching.checked(broken, 0, False, study))
        data["commands"]["domain"][0] = "SELECT 1"
        with self.assertRaisesRegex(ValueError, "EF domain SQL"):
            list(order_batching.checked(data, 0, False, study))

    def test_activation_allocations(self):
        """Verify each exchanged library, trace comparison and unchanged PostgreSQL commands."""
        for study, previous in (
            (order_allocations.ACTIVATION, "result"),
            (order_allocations.TRANSITION_TRACE, "activation"),
            (order_allocations.FIRST_PREFIX, "transition-trace"),
            (order_allocations.PROCESS_PREFIX, "transition-trace"),
        ):
            with self.subTest(study=study.stock.folder):
                reports = order_allocations.replay_activation(PROBE, study)
                total = 221184 if study is order_allocations.PROCESS_PREFIX else 165888
                self.assertEqual(sum(run["orders"] for run in reports.values()), total)
                for schedule in order_batching.SCHEDULES:
                    old = read_trials(PROBE / previous / schedule)
                    current = read_trials(PROBE / study.stock.folder / schedule)
                    for name, trial in current.items():
                        self.assertEqual(trial["commands"], old[name]["commands"])
                for wave in ("paired", "repeat", *study.extra_passes):
                    self.assertEqual(
                        len(reports[wave]["paired"]["bytesPerOrder"]["byPair"]), 6
                    )

    def test_prefix_warmup_changes_only_the_initial_path(self):
        """Reject a duplicated SDK pin and compare evidence across warmup orders."""
        study = order_allocations.PROCESS_PREFIX
        for revision in study.pair.revisions.values():
            with self.assertRaisesRegex(ValueError, "distinct SDK revisions"):
                order_allocations.prefix_study(
                    study.stock, study.meters["after"], revision
                )
        for initial, missing in (("before", "before"), ("after", "first")):
            first = read_json(
                PROBE / "process-prefix-first" / f"{initial}-meter/summary.json"
            )
            second = read_json(
                PROBE / "process-prefix" / f"{missing}-meter/summary.json"
            )
            for key in ("sdk", "runtime", "version", "evidence"):
                self.assertEqual(first[key], second[key])

    def test_prefix_costs_preserve_every_appended_event(self):
        """Allow free appends while rejecting omissions, bad digests and excess costs."""
        rows = read_json(PROBE / "process-prefix/after-meter/counters.json")["results"]
        first = rows[0]
        order_placement.prefix_costs([{**first, "Bytes": 0}, *rows[1:]])
        for change in (
            {"Appended": 31},
            {"Events": 31},
            {"Appended": 31, "Events": 31},
            {"digest": "a" * 64},
            {"Bytes": -1},
            {"Bytes": first["total"] + 1},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                order_placement.prefix_costs([{**first, **change}, *rows[1:]])

    def test_transition_trace_requires_occurrences_and_disjoint_bytes(self):
        """Reject lost reads, changed evidence and impossible allocation totals."""
        record = read_json(PROBE / "transition-trace/after-meter/counters.json")
        rows = record["results"]
        first = rows[0]
        by_kind = first["byKind"]
        read = by_kind["ObservationRead"]
        for change in (
            {"digest": "a" * 64},
            {"total": first["BufferBytes"]},
            {
                "byKind": {
                    **by_kind,
                    "ObservationRead": {**read, "count": read["count"] - 1},
                }
            },
            {"byKind": {**by_kind, "ObservationRead": {**read, "bytes": -1}}},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                order_placement.transition_trace_costs(
                    [{**first, **change}, *rows[1:]], record["count"]
                )
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            order_placement.transition_trace_costs(rows[:-1], record["count"])

    def test_activation_counters_require_full_evidence_and_disjoint_costs(self):
        """Reject a missing order, an inconsistent digest or double-counted costs."""
        data = read_json(PROBE / "activation/before-meter/counters.json")["results"]
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            order_placement.activation_costs(data[:-1])
        for change in (
            {"digest": "0" * 64},
            {"total": data[0]["StateBytes"]},
            {"ObserveBytes": -1},
        ):
            with (
                self.subTest(change=change),
                self.assertRaisesRegex(ValueError, "activation counters"),
            ):
                order_placement.activation_costs([{**data[0], **change}, *data[1:]])

    def test_write_response(self):
        """Recompute the published and matched comparisons, including the provider clocks."""
        for name, orders in (
            ("result", 110592),
            ("result-pair", 110592),
            ("result-commands", 18432),
        ):
            reports = order_batching.replay(PROBE, order_batching.STUDIES[name])
            self.assertEqual(sum(r["orders"] for r in reports.values()), orders)
        report = order_write_response.summarize(PROBE)
        self.assertEqual(report, read_json(PROBE / "result/summary.json"))
        self.assertEqual(report["paired"]["sdkOver"]["scalar"]["waitUs"]["pairs"], 36)

    def test_response_clock_rejection(self):
        """A second read or invalid clock breaks attribution to a single receive."""
        trial = read_trials(PROBE / "result/default", ("first",))["first"]
        item = trial["samples"][0]["intervals"][0]
        point = order_write_response.point(item)
        for change in (
            {"Reads": 2},
            {"Received": point["Posted"] - 1},
            {"End": point["End"] + 1},
        ):
            with (
                self.subTest(change=change),
                self.assertRaisesRegex(ValueError, "response clocks"),
            ):
                order_write_response.point({**item, "Write": {**point, **change}})

    def test_primary_key_write_plans(self):
        """Replay the command, throughput and SQL controls without depending on a speedup."""
        for study, orders in (("primary", 110592), ("commands", 18432)):
            reports = order_batching.replay(PROBE, order_batching.STUDIES[study])
            self.assertEqual(sum(r["orders"] for r in reports.values()), orders)
            for report in reports.values():
                self.assertEqual(
                    report["commands"]["guarded"], report["commands"]["sdk"]
                )
        folder = PROBE / "primary/plans"
        self.assertEqual(
            order_write_plans.summarize(folder, PROBE),
            read_json(folder / "summary.json"),
        )
        server = read_json(folder / "server.json")
        sql = server["queries"]["baseline"]
        server["samples"][12]["calls"] -= 1
        with self.assertRaisesRegex(ValueError, "Incomplete prepared"):
            order_write_plans.paired(server, sql)

    def test_primary_key_chain_must_match(self):
        """Never diagnose a different number of identity guards as this three-insert chain."""
        server = read_json(PROBE / "primary/plans/server.json")
        with self.assertRaisesRegex(ValueError, "Unexpected write shape"):
            order_write_plans.variants(server["queries"]["plain"])

    def test_combined_write_and_profiles(self):
        """Keep the instrumented transactions separate from throughput and trace trials."""
        reports = {
            name: order_batching.replay(PROBE, order_batching.STUDIES[name])
            for name in ("locked", "before", "after")
        }
        self.assertEqual(
            sum(row["orders"] for group in reports.values() for row in group.values()),
            147456,
        )
        for label in ("before", "after"):
            case = reports[label]["profile"]["cases"]["contended"]
            self.assertEqual(case["sdkOver"]["ef"]["writesUs"]["pairs"], 36)
            self.assertNotIn("ordersPerSecond", case["medians"]["sdk"])
        baseline = reports["locked"]["ordinary"]["cases"]["contended"]["createsOverEf"]
        self.assertEqual(baseline["ordersPerSecond"]["pairs"], 36)

    def test_shared_profile_excludes_waiters_and_rejects_invalid_intervals(self):
        """Cover partition arithmetic and fail on dropped, overlapping or extra commands."""
        count = order_batching.matrix.COUNT
        item = {"Transaction": 10000, "Commands": [1000, 2000, 4000]}
        row = {"intervals": [item] * count, "elapsed": 12000 * count}
        self.assertEqual(
            order_batching.phases(row, 3),
            {
                "lockingUs": 3,
                "writesUs": 4,
                "otherTransactionUs": 3,
                "outsideUs": 2,
                "transactionUs": 10,
                "cycleUs": 12,
            },
        )
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            order_batching.phases({**row, "elapsed": 9999 * count}, 3)
        for commands in ([1, 2], [1, 2, 3, 4], [1, 2, -1], [1, 2, 10000]):
            with (
                self.subTest(commands=commands),
                self.assertRaisesRegex(ValueError, "provider"),
            ):
                broken = [{**item, "Commands": commands}, *row["intervals"][1:]]
                order_batching.phases({**row, "intervals": broken}, 3)

    def test_batching_rejects_damaged_controls(self):
        """Reject missing commands, swapped arms, bad clocks and a changed trace policy."""
        data = read_trials(PROBE / "batching/ordinary", ("first",))["first"]
        with self.assertRaisesRegex(ValueError, "setup"):
            list(order_batching.checked(data, 0, True))
        rows = data["samples"]
        for change in ({"arm": rows[1]["arm"]}, {"cpuNs": 0}, {"handoff": False}):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "CPU"):
                damaged = [{**rows[0], **change}, *rows[1:]]
                list(order_batching.checked({**data, "samples": damaged}, 0, False))
        data["commands"]["sdk"].pop()
        with self.assertRaisesRegex(ValueError, "dispatch"):
            list(order_batching.checked(data, 0, False))

    def test_inline_replicas_separate_spread_from_effect(self):
        """Flipping duplicate identities must leave the estimate untouched."""
        row = {
            key: dict.fromkeys(
                (
                    "pooledP99Ms",
                    "ordersPerSecond",
                    "bytesPerOrder",
                    "batchP50Us",
                    "batchP99Us",
                ),
                value,
            )
            for key, value in (
                ("old", 10),
                ("oldCopy", 30),
                ("new", 20),
                ("newCopy", 20),
            )
        }
        swapped = {**row, "old": row["oldCopy"], "oldCopy": row["old"]}
        result = order_allocations.replica_effects({"first": row})
        self.assertEqual(result, order_allocations.replica_effects({"first": swapped}))
        self.assertEqual(result["pooledP99Ms"]["newOverOld"], 1)
        self.assertEqual(result["pooledP99Ms"]["medianDuplicateSpread"], 1)

    def test_allocation_replay(self):
        """Verify all saved outcomes, both rotations and the independent integrated rerun."""
        reports = order_allocations.replay(PROBE)
        self.assertEqual(sum(row["orders"] for row in reports.values()), 860160)
        for prefix in ("", "integrated/"):
            for name in (
                "handoff",
                "handoff-repeat",
                "inline-handoff",
                "inline-handoff-repeat",
            ):
                case = reports[prefix + name]["cases"]["contended"]
                for arm in ("sdk", "csharp"):
                    self.assertEqual(case[arm]["retries"]["after"], 0)
                    self.assertGreater(case[arm]["hints"]["after"], 0)

    def test_state_studies_replay(self):
        """Check each library swap, including both duplicate-worker schedules."""
        for study, expected in (
            (order_allocations.FIELDS, 593920),
            (order_allocations.VALIDATION, 593920),
            (order_allocations.PROPERTIES, 856064),
            (order_allocations.UPDATES, 856064),
            (order_allocations.BINARY, 987136),
            (order_allocations.CONVERSION, 1183744),
            (order_allocations.PORTABLE, 987136),
            (order_allocations.SUBJECTS, 987136),
        ):
            with self.subTest(study=study.folder):
                reports = order_allocations.replay(PROBE, study)
                self.assertEqual(
                    sum(run["orders"] for run in reports.values()), expected
                )
                for name in (*study.waves, *(key for key, _ in study.controls)):
                    for launch in reports[name]["launches"].values():
                        self.assertEqual(len(launch), 4)
                        self.assertTrue(
                            all(row["attemptsPerOrder"] == 1 for row in launch.values())
                        )

    def test_provider_breakdown_keeps_signed_samples_separate_from_exact_totals(self):
        """Reconstruct both overlapping views directly from weighted samples."""
        for label in ("before", "after"):
            folder = PROBE / "binary-capabilities" / label
            summary = read_json(folder / "summary.json")
            outside = writers = 0
            for arm, record in read_trials(folder, ("sdk", "csharp")).items():
                sign = 1 if arm == "sdk" else -1
                for sample in record["sites"]:
                    size = sign * sample["weight"] / record["count"]
                    if not sample["site"].startswith("Npgsql."):
                        outside += size
                    if sample["type"] == "System.Text.Json.Utf8JsonWriter":
                        writers += size
            self.assertEqual(outside, summary["sampledExcessOutsideNpgsql"])
            self.assertEqual(writers, sum(summary["sampledWriterSites"].values()))

    def test_conversion_costs_keep_cold_samples_and_separate_controls(self):
        """Count both point keys once each and exclude the repeated control."""
        rows = [
            {
                "Type": name,
                "Actual": n,
                "Buffer": 7,
                "Writer": 8,
                "Encode": 9,
                "Read": 10,
            }
            for name, n in (("String", 2), ("Stock", 3), ("String", 4), ("Outcome", 0))
        ]
        count = order_placement.JSON_CONVERSION.count
        cold = [{**rows[0], "Actual": count + 2}, *rows[1:]]
        result = order_placement.conversion_costs([cold] + [rows] * (count - 1))
        self.assertEqual(result["bytesPerOrder"], 9)
        self.assertEqual(result["meanBytesPerOrder"], 10)
        self.assertEqual(
            result["byResultType"], {"String": 6, "Stock": 3, "Outcome": 0}
        )
        self.assertEqual(result["freshWriterControl"]["Writer"], 32)

    def test_conversion_costs_reject_changed_path_or_missing_control(self):
        """Reject missing calls and corrupt costs even outside the median."""
        samples = read_json(PROBE / "json-conversion/after-json/counters.json")[
            "results"
        ]
        sample = samples[-1]
        for change in (
            {"Type": "Stock"},
            {"Actual": False},
            {"Read": -1},
            {"Writer": 0},
        ):
            damaged = [{**sample[0], **change}, *sample[1:]]
            with self.assertRaisesRegex(ValueError, "conversion"):
                order_placement.conversion_costs([*samples[:-1], damaged])
        with self.assertRaisesRegex(ValueError, "path"):
            order_placement.conversion_costs([*samples[:-1], sample[:-1]])

    def test_portable_value_savings_are_confined_to_transition_returns(self):
        """Account for each missing wrapper and retain every other constructor stack."""
        root = PROBE / order_allocations.PORTABLE.folder
        before, after = (
            read_json(root / f"{label}-values/counters.json")["results"]
            for label in ("before", "after")
        )
        self.assertEqual(before["bytes"], after["bytes"])
        for old, new in zip(before["samples"], after["samples"], strict=True):
            # The fixture returns once each for debit, submit, reserve and enqueue.
            returns = {
                site: n
                for site, n in old.items()
                if "Engine.ExecuteOutcome" in site.split(" / ")
            }
            self.assertEqual(sum(returns.values()), 4)
            self.assertEqual({k: n for k, n in old.items() if k not in returns}, new)

    def test_subject_identity_requires_an_earlier_matching_wrapper(self):
        """Reject reuse across subjects, forward references and incompatible keys."""
        root = PROBE / order_allocations.SUBJECTS.folder
        rows = read_json(root / "after-subjects/counters.json")["results"]
        for change in (
            {"firstWrapper": 0},
            {"firstWrapper": 3},
            {"firstWrapper": True},
            {"sameReadContract": True},
            {"sameReadText": False},
            {"firstText": 0},
        ):
            sample = rows[0].copy()
            sample[2] = {**sample[2], **change}
            with self.assertRaisesRegex(ValueError, "subject"):
                order_placement.subject_counts([sample, *rows[1:]])

    def test_subject_reuse_accounts_for_all_removed_wrappers(self):
        """Reconcile independently counted constructors with identities at the host."""
        root = PROBE / order_allocations.SUBJECTS.folder
        for label, expected in (("before", [0, 1, 2, 3]), ("after", [0, 1, 1, 1])):
            samples = read_json(root / f"{label}-subjects/counters.json")["results"]
            identities = order_placement.subject_counts(samples)
            self.assertEqual(identities["firstWrapper"], expected)
            stacks = read_json(root / f"{label}-values/counters.json")["results"][
                "samples"
            ]
            for sites in stacks:
                count = sum(
                    n
                    for site, n in sites.items()
                    if "Engine.ExecuteTransition" in site.split(" / ")
                )
                self.assertEqual(count, identities["wrappersPerOrder"])

    def test_balanced_positions_split_builds_within_every_launch(self):
        """Rotating startup must still put one copy of each build on each parity."""
        for study in (
            order_allocations.CONVERSION,
            order_allocations.PORTABLE,
            order_allocations.SUBJECTS,
        ):
            for name, inline in study.controls:
                if name not in study.balanced_positions:
                    continue
                design = study.replica_design(name, inline)
                for i in range(len(order_completion.LAUNCHES)):
                    roles, _ = order_completion.warm_layout(i, design)
                    versions = [design[role][0] for role in roles.values()]
                    for group in (versions[::2], versions[1::2]):
                        self.assertCountEqual(group, ["baseline", "candidate"])

    def test_runtime_pairs_require_the_native_libraries_and_alternating_launches(self):
        """Reject a substituted DLL or an unbalanced pair before comparing timings."""
        study = order_allocations.CONVERSION
        root = PROBE / study.folder
        control = read_json(root / "before-runtime/counters.json")
        inputs = read_json(root / "warm/inputs.json")
        inputs["libraries"] = {
            "baseline": inputs["libraries"]["old"],
            "candidate": inputs["libraries"]["new"],
        }
        record = read_json(root / "runtime-pairs/pairs.json")
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            record["pairs"][1].reverse()
            dump(folder / "pairs.json", record)
            with self.assertRaisesRegex(ValueError, "launch"):
                order_allocations.runtime_report(folder, study, inputs, control)
            record["pairs"][1].reverse()
            record["binaries"]["candidate"] = record["binaries"]["baseline"]
            dump(folder / "pairs.json", record)
            with self.assertRaisesRegex(ValueError, "dependencies"):
                order_allocations.runtime_report(folder, study, inputs, control)

    def test_runtime_costs_check_work_and_convert_ticks(self):
        """Reject a missing batch or skipped operation before computing unit costs."""
        rows = {
            "operations": 6,
            "batch": 1024,
            "bytes": [4096] * 16,
            "ticks": [2048] * 16,
            "frequency": 1000000,
        }
        self.assertEqual(
            order_placement.runtime_costs(rows),
            {"bytesPerOrder": 4, "microsecondsPerOrder": 2},
        )
        for change in (
            {"operations": 5},
            {"bytes": [4096]},
            {"ticks": [0] * 16},
            {"frequency": 0},
        ):
            with self.assertRaisesRegex(ValueError, "runtime"):
                order_placement.runtime_costs({**rows, **change})

    def test_binary_costs_weight_only_observed_operators(self):
        """Use unequal prices to catch unweighted sums and double counting."""
        record = read_json(PROBE / "binary-capabilities/before-operators/counters.json")
        rows = record["results"]
        for op, cost in rows["costs"].items():
            cost.update(lookup={"Eq": 5, "Ne": 2, "Div": 99}.get(op, 0), wrap=0)
        rows["costs"]["Eq"]["wrap"] = 1
        result = order_placement.binary_costs(rows)
        self.assertEqual(result["bytesPerOrder"], 22)
        self.assertEqual(result["prebuiltBytesPerOrder"], 4)

    def test_binary_costs_reject_changed_paths_and_identifiers(self):
        """A missing check or renamed operator must invalidate the comparison."""
        record = read_json(PROBE / "binary-capabilities/after-operators/counters.json")
        rows = record["results"]
        for change in (
            {"id": "expr.operator.binary.ne"},
            {"lookup": -1},
            {"wrap": False},
        ):
            costs = {**rows["costs"], "Eq": {**rows["costs"]["Eq"], **change}}
            with self.assertRaisesRegex(ValueError, "Eq"):
                order_placement.binary_costs({**rows, "costs": costs})
        rows["samples"][-1]["Eq"] -= 1
        with self.assertRaisesRegex(ValueError, "calls"):
            order_placement.binary_costs(rows)

    def test_update_intervals_do_not_double_count_reads(self):
        """A byte inside a nested original read must be removed from the parent interval."""
        record = read_json(PROBE / "transition-updates/before-updates/counters.json")
        debit = record["results"]["debit"]
        count = record["count"]
        report = order_placement.update_traffic(record["results"], count)
        costs = report["bytesPerOrder"]
        self.assertEqual(costs["Read"] + costs["Original"], debit["Read"] / count)
        self.assertEqual(
            costs["Evaluate"] + costs["Operands"] + costs["Typed"],
            debit["Evaluate"] / count,
        )
        self.assertEqual(
            sum(costs.values()) + report["unattributed"], debit["Total"] / count
        )

    def test_update_intervals_reject_impossible_measurements(self):
        """Reject missing sets, impossible nesting, corrupted totals and updates on creates."""
        record = read_json(PROBE / "transition-updates/before-updates/counters.json")
        rows = record["results"]
        debit = rows["debit"]
        for name, changes in (
            ("debit", {"Sets": debit["Sets"] - 1}),
            ("submit", {"Calls": 1}),
            ("hold", {"Total": 1}),
            ("enqueue", {"Read": False}),
            ("debit", {"Original": debit["Read"] + 1}),
            ("debit", {"Typed": debit["Evaluate"]}),
            ("debit", {"Total": debit["Candidate"]}),
        ):
            with self.subTest(name=name, changes=changes):
                sample = {**rows, name: {**rows[name], **changes}}
                with self.assertRaisesRegex(ValueError, name):
                    order_placement.update_traffic(sample, record["count"])

    def test_role_reversal_checks_loaded_libraries(self):
        """Replaying the original samples under reversed labels must fail on worker hashes."""
        study = order_allocations.PROPERTIES
        folder = PROBE / study.folder / "warm"
        inputs = read_json(folder / "inputs.json")
        libraries = {
            "baseline": inputs["libraries"]["old"],
            "candidate": inputs["libraries"]["new"],
        }
        with self.assertRaisesRegex(ValueError, "Changed contention worker"):
            order_completion.warm_report(
                PROBE, folder, inputs, libraries, study.pair, study.design("reversed")
            )

    def test_projection_traffic_rejects_overlapping_or_missing_counters(self):
        """Nested hit bytes cannot be counted twice or attributed to a single receiver."""
        record = read_json(PROBE / "clr-properties/before-traffic/counters.json")
        rows = record["results"]
        for name, changes in (
            ("stock", {"Calls": record["count"]}),
            ("request", {"Vectors": rows["request"]["bytes"]}),
            ("missing", {"Getters": False}),
            ("stock", {"Paths": -1}),
        ):
            with self.subTest(name=name, changes=changes):
                sample = {**rows, name: {**rows[name], **changes}}
                with self.assertRaisesRegex(ValueError, name):
                    order_placement.projection_traffic(sample, record["count"])

    def test_projection_traffic_uses_matching_control_after_reordering(self):
        """A valid transition runtime cannot hide a mismatched projection runtime."""
        folder = PROBE / "clr-properties"
        reports = {
            key: read_json(folder / key / "summary.json")
            for key in ("before-traffic", "before-projection", "before-transition")
        }
        reports["before-projection"]["version"] += "-other"
        study = order_allocations.PROPERTIES._replace(
            costs=(order_placement.TRANSITION, order_placement.PROJECTION)
        )
        with self.assertRaisesRegex(ValueError, "diagnostic runtime"):
            order_allocations.check_evidence(reports, study)

    def test_projection_traffic_preserves_unattributed_bytes(self):
        """Keep any measured overhead outside all four direct intervals visible."""
        rows = {
            key: {
                "Calls": calls,
                "Paths": 1,
                "Vectors": 2,
                "Wrappers": 3,
                "Getters": 0,
                "bytes": 7,
            }
            for key, calls in (("request", 1), ("stock", 2), ("missing", 1))
        }
        result = order_placement.projection_traffic(rows, 1)
        self.assertEqual(result["unattributed"], 3)
        self.assertEqual(result["total"], 21)

    def test_buffer_counts_enforce_projection_boundaries(self):
        """Reject partial samples, misplaced validation and malformed byte counts."""
        record = read_json(PROBE / "validation-buffers/before-arrays/counters.json")
        rows = record["results"]
        for name, changes in (
            ("debit", {"Calls": 1}),
            ("hold", {"Original": rows["hold"]["Original"] + record["count"]}),
            ("submit", {"Writes": True}),
            ("enqueue", {"Flags": -1}),
            ("submit", {"Calls": record["count"] - 1}),
        ):
            with self.subTest(name=name, changes=changes):
                sample = {**rows, name: {**rows[name], **changes}}
                with self.assertRaisesRegex(ValueError, name):
                    order_placement.validation_arrays(sample, record["count"])
        # A genuine write changes the finding, not the validity of the counter.
        rows["submit"]["Writes"] = 1
        report = order_placement.validation_arrays(rows, record["count"])
        self.assertEqual(report["writes"], 1)

    def test_buffer_diagnostic_requires_same_runtime(self):
        """Prevent attributing allocation changes using a different runtime."""
        folder = PROBE / "validation-buffers"
        reports = {
            key: read_json(folder / key / "summary.json")
            for key in ("before-arrays", "before-transition")
        }
        reports["before-arrays"]["version"] += "-other"
        with self.assertRaisesRegex(ValueError, "diagnostic runtime"):
            order_allocations.check_evidence(reports, order_allocations.VALIDATION)

    def test_socket_controls_cannot_be_interchanged(self):
        """Reject a complete inline schedule presented as a default-worker control."""
        folder = PROBE / "state-fields/replicas"
        inputs = read_json(folder / "inputs.json")
        pair = order_allocations.FIELDS.pair
        inputs["libraries"] = {
            version: inputs["libraries"][key]
            for key, version in (("old", "baseline"), ("new", "candidate"))
        }
        order_allocations.replica_report(
            PROBE, folder, inputs, pair, order_allocations.duplicates("1")
        )
        with self.assertRaisesRegex(ValueError, "warm comparison inputs"):
            order_allocations.replica_report(
                PROBE, folder, inputs, pair, order_allocations.duplicates("0")
            )

    def test_projection_costs_require_all_three_inputs(self):
        """Reject omitted read misses, arbitrary totals and invalid allocation counters."""
        record = read_json(PROBE / "state-fields/before-projection/counters.json")
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            for changes in (
                {"missing": 0},
                {"stock": -1},
                {"total": 1},
                {"request": True},
                {"missing": None},
            ):
                rows = {**record["results"], **changes}
                if changes.get("missing", 0) is None:
                    del rows["missing"]
                dump(folder / "counters.json", {**record, "results": rows})
                with (
                    self.subTest(changes=changes),
                    self.assertRaisesRegex(ValueError, "projection"),
                ):
                    order_placement.cost_summary(
                        folder, PROBE, record["sdk"], order_placement.PROJECTION
                    )

    def test_subject_profiles_reject_both_extra_inventory_reads(self):
        """Replay both excluded pairs against the accepted baseline's exact binaries."""
        study = order_allocations.SUBJECTS
        root = PROBE / study.folder
        control = read_trials(root / "before", ("sdk", "csharp"))
        for folder in ("excluded-before", "excluded-before-repeat"):
            records = read_trials(root / folder, ("sdk", "csharp"))
            for arm, record in records.items():
                expected = control[arm]
                for field in ("sdk", "sources", "binaries", "analyzer", "client"):
                    self.assertEqual(record[field], expected[field])
                self.assertEqual(record["reads"], 2 if arm == "sdk" else 1)
                self.assertEqual(record["hints"] + record["reads"], record["count"])
            with self.assertRaisesRegex(ValueError, "Invalid shared-stock profile"):
                order_allocations.profile(
                    PROBE,
                    root / folder,
                    study.pair.baseline,
                    control["sdk"]["binaries"]["Npgsql.dll"],
                    detail=study.detail,
                )

    def test_shared_profile_rejects_wrong_path(self):
        """A matched order count cannot hide extra reads or a changed provider."""
        record = read_trials(PROBE / "allocations/before", ["sdk"])["sdk"]
        expected = (record["sdk"], record["sources"], record["binaries"]["Npgsql.dll"])
        for changes in (
            {"hints": record["count"] - 2, "reads": 2},
            {"skus": 8},
            {"binaries": {**record["binaries"], "Npgsql.dll": "0" * 64}},
            {"sites": record["sites"][:1]},
        ):
            with self.subTest(fields=list(changes)), self.assertRaises(ValueError):
                order_allocations.checked_profile(
                    {**record, **changes}, "sdk", *expected
                )

    def test_process_and_transition_payloads_are_independent_guards(self):
        """Either digest changing must fail even with identical counts and access costs."""
        reports = {}
        for label, revision in order_allocations.PROCESS.revisions.items():
            for kind in order_allocations.PROCESS.costs:
                name = f"{label}-{kind.name}"
                reports[name] = order_placement.cost_summary(
                    PROBE / "allocations" / name, PROBE, revision, kind
                )
        order_allocations.check_evidence(reports)
        for name in ("after-storage", "after-trace-reads"):
            changed = {**reports, name: {**reports[name], "evidence": "0" * 64}}
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(ValueError, "evidence"),
            ):
                order_allocations.check_evidence(changed)

    def test_warm_wave_weighting(self):
        """Take the median across independent launches, never a median of wave medians."""
        reports = {}
        for wave, values in (("warm", [1, 2, 3, 10]), ("repeat", [4, 5, 6, 7])):
            launches = {
                index: {
                    key: {"cost": value if key == "new" else 1}
                    for key in order_completion.WARM
                }
                for index, value in enumerate(values)
            }
            reports[wave] = {"orders": 16, "launches": launches}
        result = order_allocations.combined(reports)
        self.assertEqual(result["launches"], 8)
        self.assertEqual(result["ratios"]["newOverOld"]["cost"], 4.5)

    def test_socket_boundaries_allow_early_reply(self):
        """A reply may win the submission race without changing elapsed phase totals."""
        point = {
            "Prior": 1,
            "Setup": 2,
            "Start": 3,
            "FlushSetup": 5,
            "Socket": 9,
            "Receive": 10,
            "Posted": 11,
            "Received": 16,
            "Result": 20,
            "Disposed": 22,
            "Resumed": 26,
            "Ready": False,
            "Submitted": 24,
            "Sender": 3,
            "Receiver": 4,
            "Caller": 3,
            "Calls": 1,
        }
        parts = order_completion.durations(point)
        self.assertEqual(parts["Send"], 4)
        self.assertEqual(parts["Wait"], 5)
        self.assertEqual(parts["Resume"], 4)
        self.assertEqual(sum(parts.values()), 25)
        self.assertEqual(parts, order_completion.durations({**point, "Submitted": 12}))
        for key, value in (
            ("Received", 10),
            ("Calls", 2),
            ("Submitted", 27),
            ("Sender", 0),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                order_completion.durations({**point, key: value})

    def test_socket_chain_rejects_damaged_evidence(self):
        """A valid duration alone cannot establish serial execution or cancellation."""
        row = read_trials(PROBE / "completion/receive", ("first",))["first"]["samples"][
            0
        ]
        span, tick = next(
            (s, t)
            for s, t in zip(row["spans"], row["ticks"], strict=True)
            if s["Variant"] == "sdk"
        )
        spec = order_completion.BEFORE
        result = order_completion.measure(span, tick, spec, "sdk")
        self.assertEqual(result["Insert"], span["Insert"] / 1000)
        first, second, third = span["Samples"]
        for changed in (
            {"Samples": [first, {**second, "Prior": second["Prior"] - 1}, third]},
            {"Cancellable": 2},
            {"Dispatch": span["Dispatch"] + 1},
        ):
            with self.assertRaises(ValueError):
                order_completion.measure({**span, **changed}, tick, spec, "sdk")

    def test_socket_workers_check_the_live_setting(self):
        """A worker that disagrees with its assigned mode invalidates the launch."""
        folder = PROBE / "completion/scheduler"
        manifest = order_placement.read_json(folder / "inputs.json")
        with self.assertRaisesRegex(ValueError, "Wrong worker setting"):
            order_reduction.paired_report(
                PROBE,
                folder,
                manifest,
                order_completion.ADAPTER,
                expected={"inline": {"baseline": "1", "candidate": "0"}},
            )

    def test_warm_workers_rotate_roles_and_predecessors(self):
        """Each treatment must see every startup slot and every other predecessor equally."""
        slots = Counter()
        for index in range(4):
            roles, sequence = order_completion.warm_layout(index)
            slots.update(roles.items())
            rows = [roles[arm] for number, arm in sequence if number >= 0]
            blocks = [rows[i : i + 4] for i in range(0, len(rows), 4)]
            positions = Counter(
                (position, label)
                for block in blocks
                for position, label in enumerate(block)
            )
            adjacent = Counter(edge for block in blocks for edge in pairwise(block))
            self.assertEqual(len(positions), 16)
            self.assertEqual(len(adjacent), 12)
            self.assertEqual(set(positions.values()), {8})
            self.assertEqual(set(adjacent.values()), {8})
        self.assertEqual(len(slots), 16)
        self.assertEqual(set(slots.values()), {1})

    def test_socket_completion_replay(self):
        """Check all outcomes and separate the same-build scheduler and adapter studies."""
        reports = order_completion.replay(PROBE)
        self.assertEqual(sum(r["orders"] for r in reports.values()), 503296)
        for name in ("receive", "inline", "after", "after-inline", "spacing"):
            self.assertEqual(
                sum(c["reads"] for c in reports[name]["completion"].values()),
                3 * reports[name]["orders"],
            )
        self.assertEqual(len(reports["scheduler"]["paired"]["batchP99Us"]["byPair"]), 6)
        self.assertEqual(
            reports["inline-handoff"]["cases"]["contended"]["sdk"]["retries"]["after"],
            0,
        )

    def test_insert_dispatch_schedule(self):
        """Each implementation occupies every position and follows every other one."""
        for spec in order_insert_dispatch.PROFILES.values():
            width = len(spec.modes)
            orders = [
                [spec.mode(0, 0, block * width + pos) for pos in range(width)]
                for block in range(width)
            ]
            for column in zip(*orders, strict=True):
                self.assertCountEqual(column, spec.modes)
            self.assertCountEqual(
                [pair for row in orders for pair in pairwise(row)],
                [(a, b) for a in spec.modes for b in spec.modes if a != b],
            )

    def test_insert_dispatch_rejects_changed_calls(self):
        """Detect unaccounted dispatch, missing provider marks and disabled cancellation."""
        data = read_trials(PROBE / "dispatch/wire", ("first",))["first"]
        row = data["samples"][0]
        span, tick = next(
            (s, t)
            for s, t in zip(row["spans"], row["ticks"], strict=True)
            if s["Variant"] == "sdk"
        )
        spec = order_insert_dispatch.PROFILES["wire"]
        values = order_insert_dispatch.measurements(span, tick, spec, "sdk")
        self.assertAlmostEqual(
            values["Dispatch"],
            values["Return"] + sum(values[key] for key in spec.clocks),
        )
        for change in (
            {"Marks": 0},
            {"Clock": {**span["Clock"], "Socket": span["Dispatch"]}},
            {"Parameters": 14},
            {"Cancellable": 0},
            {"Submissions": 2},
            {"Variant": "three"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                order_insert_dispatch.measurements(
                    {**span, **change}, tick, spec, "sdk"
                )

    def test_insert_dispatch_replay(self):
        """Keep the four diagnostics distinct from the uninstrumented paired comparison."""
        reports = order_insert_dispatch.replay(PROBE)
        self.assertEqual(sum(item["orders"] for item in reports.values()), 294_912)
        self.assertEqual(
            reports["profile"]["providerDigest"], reports["final"]["providerDigest"]
        )
        self.assertNotIn("Encode", reports["final"]["medians"]["sdk"])
        self.assertNotIn("Socket", reports["layers"]["medians"]["sdk"])
        for name in ("handoff", "handoff-repeat", "read-handoff"):
            sdk = reports[name]["cases"]["contended"]["sdk"]
            self.assertEqual(sdk["retries"]["after"], 0)
            self.assertGreater(sdk["hints"]["after"], 0)

    def test_insert_profile_rejects_missing_work_and_changed_sql(self):
        """A skipped insert or a result-bearing count control invalidates attribution."""
        data = read_trials(PROBE / "inserts/profile", ("first",))["first"]
        rows = {row["mode"]: row for row in data["samples"][:4]}
        count = rows["count"]
        with self.assertRaisesRegex(ValueError, "Incomplete insert timing"):
            order_inserts.intervals(
                {**count["spans"][0], "Outbox": 0}, count["ticks"][0], "count", False
            )
        with self.assertRaisesRegex(ValueError, "insert shape"):
            order_inserts.statements(rows["drain"]["inserts"], "count")
        with self.assertRaisesRegex(ValueError, "execution count"):
            order_inserts.statements(
                [{**insert, "calls": 1} for insert in count["inserts"]], "count"
            )
        count["inserts"][0]["sql"] += " RETURNING 1"
        with self.assertRaisesRegex(ValueError, "differ beyond"):
            list(order_inserts.rounds(data, 0, False))

    def test_adjacent_inserts_follow_stock_revision(self):
        """Arrival order may vary, but each serial position must occur once."""
        data = read_trials(PROBE / "inserts/adjacent", ("first",))["first"]
        row = data["samples"][0]
        expected = list(order_inserts.observations(row, 0, 0, True))
        for key in ("ticks", "spans", "handed", "stockReads", "retries"):
            row[key].reverse()
        self.assertEqual(list(order_inserts.observations(row, 0, 0, True)), expected)
        row["spans"][0]["Revision"] = row["spans"][1]["Revision"]
        with self.assertRaises(ValueError):
            list(order_inserts.observations(row, 0, 0, True))

    def test_atomic_insert_study(self):
        """Replay all native schedules and keep the adapter comparison uninstrumented."""
        runs = order_inserts.replay(PROBE)
        self.assertEqual(sum(run["orders"] for run in runs.values()), 299_520)
        self.assertNotIn("bytes", runs["adjacent"]["medians"]["scalar"])
        for name in ("paired", "repeat"):
            metrics = runs[name]["paired"]
            self.assertNotIn("batchReducer", metrics)
            self.assertEqual(len(metrics["batchP99Us"]["byPair"]), 6)
            self.assertEqual(metrics["attemptsPerOrder"]["candidateOverControl"], 1)
        for name in ("handoff", "handoff-repeat", "read-handoff"):
            sdk = runs[name]["cases"]["contended"]["sdk"]
            self.assertEqual(sdk["retries"]["after"], 0)
            self.assertGreater(sdk["hints"]["after"], 0)

    def test_reducer_intervals(self):
        """Subtract nested work once and reject impossible attempts and counter totals."""
        span = {
            "Open": 1,
            "Reads": 10,
            "Writes": 50,
            "Insert": 35,
            "Prepare": 10,
            "Commit": 8,
            "Wait": 40,
            "Attempt": 100,
            "ReadCalls": 2,
            "WriteCalls": 4,
            "Reduce": 88,
            "Host": 75,
            "Evaluate": 4,
            "Validate": 2,
            "Decision": 6,
            "Evidence": 1,
            "Bind": 1,
            "Decode": 1,
        }
        parts = order_reduction.components(span, 145, True, True)
        self.assertEqual(parts["Reducer"], 13)
        self.assertEqual(parts["Coordination"], 7)
        self.assertEqual(parts["Projection"], 4)
        self.assertEqual(parts["Update"], 15)
        self.assertEqual(parts["HostOther"], 5)
        for key, value in (
            ("ReadCalls", 1),
            ("WriteCalls", 5),
            ("Host", 90),
            ("Insert", 51),
            ("Decision", 11),
            ("Wait", 46),
            ("Evaluate", -1),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                order_reduction.components({**span, key: value}, 145, True, True)

    def test_reducer_build_comparison(self):
        """Replay both profiles, independent conflicts, and the direct library comparison."""
        runs = order_reduction.replay(PROBE)
        self.assertEqual(sum(r["orders"] for r in runs.values()), 470_016)
        self.assertEqual(runs["deep"]["instrumented"], 9_216)
        for name in ("paired", "repeat"):
            paired = runs[name]["paired"]
            self.assertEqual(len(paired["batchP50Us"]["byPair"]), 6)
            self.assertLess(paired["bytesPerOrder"]["candidateOverControl"], 1)
            self.assertNotIn("batchReducer", paired)
        self.assertEqual(len(runs["intervals"]["paired"]["batchReducer"]["byPair"]), 6)
        for name in ("handoff", "handoff-repeat", "read-handoff"):
            sdk = runs[name]["cases"]["contended"]["sdk"]
            self.assertEqual(sdk["retries"]["after"], 0)
            original = order_placement.read_json(PROBE / name / "summary.json")
            self.assertLess(
                sdk["bytes"]["after"],
                original["cases"]["contended"]["sdk"]["bytes"]["after"],
            )
        self.assertGreater(
            runs["handoff-split"]["cases"]["contended"]["sdk"]["retries"]["after"], 0
        )

    def test_queue_profile(self):
        """An uncontended wait can finish within a tick but cannot overlap a database phase."""
        data = read_trials(PROBE / "queue", ("first",))["first"]
        row = data["samples"][0]
        row["wait"][0] = 0
        order_handoff.phases(row)
        row["wait"][0] = row["ticks"][0]
        with self.assertRaisesRegex(ValueError, "Invalid queue"):
            order_handoff.phases(row)

    def test_handoff_pairs(self):
        """Check one-shot delivery, independent writers, allocations and trace consumption."""
        reports = order_handoff.replay(PROBE)
        self.assertEqual(sum(item["orders"] for item in reports.values()), 248_832)
        for name in ("handoff", "handoff-repeat", "read-handoff", "handoff-split"):
            cases = reports[name]["cases"]
            for arm in ("sdk", "csharp"):
                cost = cases["contended"][arm]
                self.assertGreater(cost["hints"]["after"], 0)
                self.assertLess(cost["bytes"]["ratio"], 1)
                self.assertEqual(cases["parallel"][arm]["hints"]["after"], 0)
                if name == "handoff-split":
                    self.assertGreater(cost["retries"]["after"], 0)
                else:
                    self.assertEqual(cost["retries"]["after"], 0)

    def test_handoff_never_replaces_a_retry_read(self):
        """Even a failed hinted first attempt must reload before its second transaction."""
        data = read_trials(PROBE / "handoff-split", ("first",))["first"]
        row = next(
            r for r in data["samples"] if r["name"] == "contended" and r["handoff"]
        )
        i = row["handed"].index(True)
        original = order_handoff.handoffs(row, 2)[1]
        row["retries"][i] = 1
        with self.assertRaisesRegex(ValueError, "revision source"):
            order_handoff.handoffs(row, 2)
        row["stockReads"][i] = 1
        self.assertEqual(order_handoff.handoffs(row, 2)[1], original + 1)

    def test_handoff_detects_policy_drift(self):
        """A valid pair cannot be reported with its treatment and control swapped."""
        data = read_trials(PROBE / "handoff", ("first",))["first"]
        data["samples"][0]["handoff"] = not data["samples"][0]["handoff"]
        with self.assertRaisesRegex(ValueError, "handoff order"):
            list(order_handoff.policies(data, 0, order_handoff.Run("handoff")))

    def test_stale_attempt_attribution(self):
        """Charge the p99 order its own stale transactions, including repeated failures."""
        row = {
            "ticks": list(range(228, 100, -1)),
            "retries": [4, 2] + [0] * 126,
            "staleRead": [5, 9] + [0] * 126,
            "staleCommit": [100, 61] + [0] * 126,
            "finalRead": [1] * 128,
            "finalCommit": [30] * 128,
        }
        shares = order_placement.attempt_shares(row)
        self.assertEqual(shares["staleCommit"]["all"], 161 / sum(row["ticks"]))
        self.assertEqual(shares["staleCommit"]["p99"], 61 / 227)
        for field, value in (
            ("retries", 0),
            ("staleRead", 0),
            ("staleCommit", -1),
            ("finalRead", 225),
        ):
            with self.subTest(field=field):
                values = row[field].copy()
                values[1] = value
                with self.assertRaisesRegex(ValueError, "Invalid attempt"):
                    order_placement.attempt_shares({**row, field: values})

    def test_admission_requires_matching_group_count(self):
        """Reject a no-gate archive relabeled as coordinated, even with valid file hashes."""
        with self.assertRaisesRegex(ValueError, "group count"):
            order_placement.summarize(
                PROBE / "optimistic",
                PROBE / "matrix",
                (PROBE / "admission.patch",),
                admission=1,
            )

    def test_admission_does_not_bypass_external_conflicts(self):
        """Independent lock instances still need retries, and one local owner avoids them."""
        reports = order_placement.replay_admission(
            PROBE, order_placement.read_json(PROBE / "blocks/summary.json")
        )
        for name in (
            "optimistic",
            "optimistic-repeat",
            "split",
            "split-repeat",
            "read-optimistic",
        ):
            self.assertTrue(
                all(
                    n > 0
                    for n in reports[name]["cases"]["contended"]["retries"].values()
                )
            )
        for name, control in (
            ("admitted", "optimistic"),
            ("admitted-repeat", "optimistic-repeat"),
            ("read-admitted", "read-optimistic"),
        ):
            coordinated = reports[name]["cases"]["contended"]
            baseline = reports[control]["cases"]["contended"]
            self.assertEqual(coordinated["retries"], {"sdk": 0, "csharp": 0})
            self.assertLess(coordinated["bytes"]["sdk"], baseline["bytes"]["sdk"])
            # Retain the prior trace savings even on independent keys with no retries to remove.
            prior = "read-sku-control" if name.startswith("read-") else "sku-control"
            old = order_placement.read_json(PROBE / prior / "summary.json")
            self.assertLess(
                reports[name]["cases"]["parallel"]["bytes"]["sdk"],
                old["cases"]["parallel"]["bytes"]["sdk"],
            )

    def test_shared_sku_crossover(self):
        """Check both layouts and keep the statement profiler out of primary timing."""
        report = order_contention.replay(PROBE)
        self.assertEqual(report["orders"], 55_296)
        self.assertEqual(len(report["launches"]), 24)
        self.assertNotIn("stockMsPerAttempt", report["native"])
        self.assertIn("stockMsPerAttempt", report["profile"])
        for mode in ("native", "profile"):
            metrics = report[mode]
            self.assertEqual(len(metrics["pooledP99Ms"]["byPair"]), 6)
            self.assertLess(metrics["bytesPerOrder"]["candidateOverControl"], 1)
            self.assertGreaterEqual(metrics["ordersPerSecond"]["duplicateSpread"], 1)

    def test_reversed_contention_layout(self):
        """Cancel an artificial placement effect and preserve the actual version ratio."""

        def fake(ratio):
            """Supply the known metric ratio from one synthetic launch."""
            return {"effects": {"rate": {"ratio": ratio, "spread": 1.05}}}

        result = order_contention.paired([(fake(1.1 * 2), fake(1.1 / 2))])
        self.assertAlmostEqual(result["rate"]["candidateOverControl"], 1.1)

    def test_shared_sku_rejects_drift(self):
        """Detect mixed binaries, wrong command order and lost lock attempts."""
        folder = PROBE / "contention"
        manifest = order_placement.read_json(folder / "inputs.json")
        runtime = order_placement.read_json(PROBE / "storage/summary.json")["runtime"]
        name, index, duplicate, profile = next(
            spec for spec in order_contention.launches() if spec[-1]
        )
        for field in ("binary", "schedule", "locks"):
            with self.subTest(field=field):
                data = read_trials(folder, [name])[name]
                row = data["samples"][0]
                if field == "binary":
                    data["ready"]["clone"]["processes"] = data["ready"]["other"][
                        "processes"
                    ]
                elif field == "schedule":
                    row["round"] += 1
                else:
                    row["statements"][0]["calls"] += 1
                with self.assertRaises(ValueError):
                    order_contention.checked_batches(
                        data, index, duplicate, profile, manifest, runtime
                    )

    def test_native_placement(self):
        """Require full pairs and evidence that the hot SKU actually saw contention."""
        report = order_placement.replay(NATIVE, PROBE / "matrix")
        self.assertEqual(report["placements"], 27_648)
        cases = report["cases"]
        self.assertEqual(set(cases), {"single", "parallel", "contended"})
        for case in cases.values():
            for metric in ("p50Us", "p99Us", "bytes"):
                self.assertEqual(case[metric]["pairs"], 36)
                self.assertEqual(len(case[metric]["trials"]), 3)
        for arm in ("csharp", "sdk"):
            self.assertEqual(cases["single"]["retries"][arm], 0)
            self.assertEqual(cases["parallel"]["retries"][arm], 0)
            self.assertGreater(cases["contended"]["retries"][arm], 0)

    def test_order_and_checks(self):
        """Reject a reordered pair and a trial missing the rollback check."""
        data = read_trials(NATIVE, ("first",))["first"]
        rows = data["samples"]
        rows[0], rows[1] = rows[1], rows[0]
        with self.assertRaisesRegex(ValueError, "order or contention"):
            list(order_placement.batches(data, 0))
        rows[0], rows[1] = rows[1], rows[0]
        data["checks"].remove("rollback")
        with self.assertRaisesRegex(ValueError, "incomplete checks"):
            list(order_placement.batches(data, 0))

    def test_impossible_observations(self):
        """Fail on impossible durations, retries and allocation counters."""
        for field, value in (
            ("allocated", 0),
            ("elapsed", 1),
            ("retries", [1] * 128),
            ("ticks", [0] * 128),
            ("ticks", [1] * 127),
        ):
            with self.subTest(field=field):
                data = read_trials(NATIVE, ("first",))["first"]
                data["samples"][0][field] = value
                with self.assertRaisesRegex(ValueError, "Invalid placement"):
                    list(order_placement.batches(data, 0))

    def test_tail_attribution(self):
        """Use the retry count on the p99 order even if a faster order retried more."""
        data = read_trials(NATIVE, ("first",))["first"]
        row = data["samples"][4]
        row["ticks"] = list(range(128, 0, -1))
        row["retries"] = [1, 3, 7] + [0] * 125
        _, _, metrics = list(order_placement.batches(data, 0))[4]
        self.assertEqual(metrics["p99Us"], 0.127)
        self.assertEqual(metrics["p99Retries"], 3)

    def test_stale_archive(self):
        """Distinguish an edited summary from a changed raw trial."""
        with TemporaryDirectory() as root:
            folder = shutil.copytree(NATIVE, Path(root) / "results")
            (folder / "summary.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "Stale placement"):
                order_placement.replay(folder, PROBE / "matrix")
            (folder / "first.json.gz").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "Changed native"):
                order_placement.replay(folder, PROBE / "matrix")

    def test_single_pass_allocation(self):
        """Require allocation savings across every trial of each SDK revision."""
        reports = order_placement.replay_study(PROBE)
        for report in reports.values():
            self.assertEqual(report["placements"], 27_648)
            self.assertEqual(
                report["cases"]["parallel"]["retries"], {"sdk": 0, "csharp": 0}
            )
        # Include every repeat on both sides, even when collection order is reversed.
        ratios = {}
        for name, reference, _ in order_placement.RUNS:
            values = reports[name]["cases"]["parallel"]["bytes"]["trials"]
            ratios.setdefault(reference, []).extend(values)
        self.assertLess(max(ratios["resumed"]), min(ratios["native"]) / 2)
        revisions = (
            "resumed",
            "prepared",
            "decision",
            "interpreter",
            "bindings",
            "finalization",
            "commands",
            "repository",
            "locked",
            "deferred",
            "normalized",
            "resolver",
            "engine",
            "validation",
            "values",
            "storage",
            "blocks",
        )
        for before, after in pairwise(revisions):
            with self.subTest(before=before, after=after):
                self.assertLess(max(ratios[after]), min(ratios[before]))

    def test_lock_reads(self):
        """Require the absent order lookup and a returned row per inventory lock."""
        stock = {
            "sql": 'SELECT id FROM "public"."stock" FOR UPDATE',
            "calls": 2,
            "rows": 2,
        }
        order = {"sql": "SELECT id FROM orders FOR UPDATE", "calls": 1, "rows": 0}
        self.assertEqual(
            order_placement.lock_counts([order, stock]), {"stock": 2, "orders": 1}
        )
        for rows in (
            [stock],
            [stock, stock, order],
            [stock, dict(order, rows=1)],
            [dict(stock, calls=1), order],
            [dict(stock, sql="SELECT id FROM stock"), order],
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                order_placement.lock_counts(rows)

    def test_setup_stage(self):
        """Preserve attribution across helper extraction without matching unrelated frames."""
        stage = order_placement.setup_stage
        engine = "Cohesive.Processes.Execution.ProcessReferenceInterpreter+Engine."
        helper = "Cohesive.Processes.Execution.ProcessExpressionReferenceEvaluation."
        self.assertEqual(stage(helper + "Evaluate(...)"), "processExpressions")
        self.assertEqual(stage(engine + "ExecuteTransition(...)"), "invocation")
        for method in (
            "CompleteDecision()",
            "OrderedSnapshot[T](...)",
            "FindSafePoint(...)",
        ):
            self.assertEqual(stage(engine + method), "finalization")
        self.assertIsNone(stage(engine + "ExecuteTransitionHelper(...)"))
        self.assertIsNone(stage("Other.Engine.CompleteDecision()"))

    def test_repository_stages(self):
        """Count command objects once across both arms, independent of caller and build number."""
        stage = order_placement.repository_stage
        repository = "Cohesive.Adapters.Postgres.PostgresEntityRepository"
        lock = repository + "+<LockLocalRow>d__72.MoveNext()"
        for site in (
            lock,
            "Npgsql.NpgsqlCommand.Execute()",
            "ConventionalStore.Commit()",
        ):
            self.assertEqual(stage(site, "Npgsql.NpgsqlParameter"), "parameters")
            self.assertEqual(stage(site, "Npgsql.NpgsqlParameter`1"), "parameters")
            self.assertEqual(
                stage(site, "Npgsql.NpgsqlParameterCollection"), "commands"
            )
        self.assertEqual(stage(lock, "AsyncStateMachineBox`1"), "rowLock")
        self.assertEqual(
            stage(repository + ".ReadSnapshot(...)", "ObservationValue"), "snapshot"
        )
        self.assertIsNone(
            stage(repository + ".ReadSnapshotCopy(...)", "ObservationValue")
        )
        self.assertIsNone(
            stage("Other+<LockLocalRow>d__4.MoveNext()", "AsyncStateMachineBox`1")
        )

    def test_native_parameter_weights(self):
        """Verify the provider totals directly against raw parameter ticks for SDK and C#."""
        for name in ("finalization", "commands", "repository"):
            folder = PROBE / name / "profile"
            profiles = order_placement.read_json(folder / "summary.json")["profiles"]
            for arm, record in read_trials(folder, ("sdk", "csharp")).items():
                expected = sum(
                    row["weight"]
                    for row in record["sites"]
                    if row["type"] == "Npgsql.NpgsqlParameter"
                    or row["type"].startswith("Npgsql.NpgsqlParameter`1[")
                )
                stages = profiles[arm]["setupBytesByType"]
                self.assertAlmostEqual(
                    sum(stages.get("parameters", {}).values()),
                    expected / record["count"],
                )

    def test_trace_storage_attribution(self):
        """Count only the trace's own blocks whether Append was inlined or not."""
        belongs = order_placement.is_trace_allocation
        for site in (
            "Cohesive.Processes.Execution.EphemeralProcessTrace.Append(value class Entry)",
            "Cohesive.Processes.Execution.ProcessReferenceInterpreter+Engine.AddTrace(...)",
        ):
            self.assertTrue(belongs(site, "Block"))
            self.assertFalse(belongs(site, "OtherBlock"))
        self.assertFalse(belongs("Other.Append(value class Entry)", "Block"))
        transition = "Cohesive.Transitions.Execution."
        for kind in ("Write", "Routing"):
            self.assertTrue(
                belongs(transition + "TransitionTraceEvent..ctor(...)", kind)
            )
            self.assertTrue(
                belongs(
                    transition + "TransitionReferenceInterpreter+Engine.AddTrace(...)",
                    kind,
                )
            )
            self.assertFalse(belongs("Other.Write(...)", kind))
        name = "Cohesive.Processes.Execution.ProcessTraceEvent"
        self.assertTrue(belongs("MoveNext()", name))
        self.assertTrue(belongs("MoveNext()", name + "[]"))

    def test_trace_reads(self):
        """Check the complete evidence digest and both sides of first access."""
        before, after = (
            order_placement.read_json(PROBE / name / "trace-reads" / "summary.json")
            for name in ("trace-control", "deferred")
        )
        self.assertEqual(before["evidence"], after["evidence"])
        self.assertEqual(before["first"], 0)
        self.assertGreater(after["first"], 0)
        self.assertEqual(after["again"], 0)
        with TemporaryDirectory() as root:
            folder = shutil.copytree(
                PROBE / "deferred" / "trace-reads", Path(root) / "reads"
            )
            path = folder / "counters.json"
            record = order_placement.read_json(path)
            record["results"]["again"][-1] = 1
            order_placement.dump(path, record)
            with self.assertRaisesRegex(ValueError, "Invalid trace read"):
                order_placement.cost_summary(
                    folder, PROBE, after["sdk"], order_placement.TRACE_READS
                )

    def test_evidence_materialization_control(self):
        """Pin the full-read client separately and account for the shifted cost."""
        with self.assertRaisesRegex(ValueError, "Changed native operation inputs"):
            order_placement.replay(PROBE / "read-deferred", PROBE / "matrix")

        def allocation(name):
            """Read the median allocated bytes for one independent placement."""
            report = order_placement.read_json(PROBE / name / "summary.json")
            return report["cases"]["parallel"]["bytes"]["sdk"]

        # The independent case places once. The shared SKU can expand on every retry.
        reads = order_placement.read_json(
            PROBE / "deferred" / "trace-reads" / "summary.json"
        )
        self.assertAlmostEqual(
            allocation("read-control"), allocation("trace-control"), delta=256
        )
        self.assertAlmostEqual(
            allocation("read-deferred") - allocation("deferred"),
            reads["first"],
            delta=256,
        )

    def test_trace_costs(self):
        """Require comparable events and separate the populated control from placement."""
        before, after = (
            order_placement.read_json(PROBE / name / "trace-costs" / "summary.json")
            for name in ("decision", "interpreter")
        )
        self.assertEqual(before["events"], after["events"])
        count = sum(before["events"].values())
        self.assertLess(after["local"], before["local"])
        self.assertGreater(after["interaction"], after["local"])
        self.assertAlmostEqual(
            before["order"] - after["order"],
            count * (before["local"] - after["local"]),
            delta=1,
        )
        with TemporaryDirectory() as root:
            folder = shutil.copytree(
                PROBE / "decision" / "trace-costs", Path(root) / "costs"
            )
            path = folder / "counters.json"
            counters = order_placement.read_json(path)
            counters["results"]["events"]["OperationCompleted"] -= 1
            order_placement.dump(path, counters)
            with self.assertRaisesRegex(ValueError, "Invalid trace costs"):
                order_placement.cost_summary(
                    folder, PROBE, before["sdk"], order_placement.TRACE
                )

    def test_interpreter_sites(self):
        """Account for each interpreter tick once, excluding the separate scheduler."""
        for name in ("decision", "interpreter", "bindings", "finalization"):
            profile = order_placement.read_json(
                PROBE / name / "profile" / "summary.json"
            )["profiles"]["sdk"]
            sites = profile["interpreterBytesByMethod"]
            stages = profile["setupBytesByType"]
            self.assertAlmostEqual(
                sum(stages["invocation"].values()), sites["Engine.ExecuteTransition"]
            )
            self.assertAlmostEqual(
                sum(stages["finalization"].values()),
                sum(
                    amount
                    for method, amount in sites.items()
                    if method.startswith(
                        (
                            "Engine.CompleteDecision",
                            "Engine.FindSafePoint",
                            "Engine.OrderedSnapshot",
                        )
                    )
                ),
            )
            self.assertIn("Engine.AddTrace", sites)
            self.assertNotIn("Engine.ReplaceToken", sites)
            self.assertAlmostEqual(
                sum(sites.values()), profile["sampledBytesPerOrder"]["interpreter"]
            )

    def test_deferred_trace_buffer(self):
        """Check storage savings without shifting work to evidence access or other tokens."""
        before, after = (
            order_placement.read_json(PROBE / name / "buffer/summary.json")
            for name in ("blocks-control", "blocks")
        )
        self.assertLess(after["placement"], before["placement"] / 2)
        for field in ("empty", "fragmented", "retained"):
            self.assertLessEqual(after[field], before[field])
        first_reads = []
        for name, buffer in (("storage", before), ("blocks", after)):
            reads = order_placement.read_json(PROBE / name / "trace-reads/summary.json")
            self.assertEqual(buffer["evidence"], reads["evidence"])
            first_reads.append(reads["first"])
            self.assertEqual(reads["again"], 0)
        self.assertEqual(first_reads[0], first_reads[1])
        self.assertEqual(before["evidence"], after["evidence"])

    def test_trace_profile_gap(self):
        """Rank sampled types against C# and check trace attribution in both profiles."""
        for name in ("storage", "blocks"):
            folder = PROBE / name / "profile"
            arms = read_trials(folder, order_placement.matrix.READERS)
            delta = Counter()
            for arm, record in arms.items():
                sign = 1 if arm == "sdk" else -1
                for site in record["sites"]:
                    delta[site["type"]] += sign * site["weight"] / record["count"]
            profile = order_placement.read_json(folder / "summary.json")["profiles"]
            self.assertAlmostEqual(
                delta["Block"], profile["sdk"]["traceBytesByType"]["Block"]
            )
            if name == "storage":
                self.assertEqual(delta.most_common(1)[0][0], "Block")
            else:
                self.assertNotEqual(delta.most_common(1)[0][0], "Block")

    def test_transition_and_token_storage(self):
        """Require identical evidence and independent reductions in both storage costs."""
        before, after = (
            order_placement.read_json(PROBE / name / "objects/summary.json")
            for name in ("storage-control", "storage")
        )
        self.assertEqual(before["evidence"], after["evidence"])
        self.assertGreater(before["eventBytes"], before["tokenBytes"])
        for field in ("eventBytes", "copies", "tokenBytes"):
            self.assertLess(after[field], before[field])
        # The uninstrumented decision counter should independently reproduce
        # the event saving. Token movement is outside this synchronous control.
        control, candidate = (
            order_placement.read_json(PROBE / name / "costs/summary.json")
            for name in ("values", "storage")
        )
        self.assertAlmostEqual(
            control["decision"] - candidate["decision"],
            before["eventBytes"] - after["eventBytes"],
            delta=2,
        )

    def test_reject_storage_drift(self):
        """Reject a lost read, a changed digest or an inconsistent copy count."""
        for field in ("events", "evidence", "copies"):
            with self.subTest(field=field):
                rows = order_placement.read_json(
                    PROBE / "storage/objects/counters.json"
                )["results"]
                sample = rows["samples"][-1]
                if field == "events":
                    sample[field]["ObservationRead"] -= 1
                elif field == "evidence":
                    sample[field] = "0" * 64
                else:
                    sample[field] -= 1
                with self.assertRaisesRegex(ValueError, "storage counters"):
                    order_placement.storage_counts(rows)

    def test_portable_construction(self):
        """Separate validation-only conversions from repeat reads on the same order."""
        before, checked, reused = (
            order_placement.read_json(PROBE / name / "constructors/summary.json")[
                "counts"
            ]
            for name in ("value-control", "validation", "values")
        )
        self.assertGreater(before["parameters"], 0)
        self.assertEqual(checked, {**before, "parameters": 0})
        self.assertGreater(reused["frameReads"], 0)
        self.assertLess(reused["frameReads"], checked["frameReads"])
        self.assertEqual(reused, {**checked, "frameReads": reused["frameReads"]})

    def test_value_counter_integrity(self):
        """Reject unstable call sites, invalid sizes and accidental substring matches."""
        sites = {
            "Engine.ResolveParameter / caller": 1,
            "Engine.ResolveParameterCopy": 2,
        }
        samples = [sites.copy() for _ in range(order_placement.VALUES.count)]
        rows = {"samples": samples, "bytes": 64}
        counts = order_placement.value_counts(rows)["counts"]
        self.assertEqual(counts, {"parameters": 1, "frameReads": 0, "other": 2})
        for invalid in (0, float("nan"), True):
            with self.assertRaises(ValueError):
                order_placement.value_counts(dict(rows, bytes=invalid))
        samples[-1]["Engine.ResolveParameterCopy"] += 1
        with self.assertRaises(ValueError):
            order_placement.value_counts(rows)

    def test_engine_setup(self):
        """Isolate the two decision changes from downstream projection and storage."""
        costs = [
            order_placement.read_json(PROBE / name / "costs/summary.json")
            for name in ("normalized", "resolver", "engine", "validation", "values")
        ]
        for before, after in pairwise(costs):
            self.assertLess(after["decision"], before["decision"])
            for key in ("projection", "construction", "typedSnapshot", "frames"):
                self.assertEqual(before[key], after[key])
        frame = "Cohesive.Transitions.Execution.TransitionReferenceInterpreter+Engine."
        self.assertEqual(
            order_placement.setup_stage(frame + ".ctor(...)"), "transitionEngine"
        )
        self.assertIsNone(order_placement.setup_stage(frame + "Run()"))
        self.assertIsNone(order_placement.setup_stage("Other.Engine..ctor(...)"))

    def test_state_field_reuse(self):
        """Check construction and projection independently of decision costs."""
        control, candidate = (
            order_placement.read_json(PROBE / name / "costs" / "summary.json")
            for name in ("state-control", "normalized")
        )
        self.assertLess(candidate["construction"], control["construction"] / 2)
        self.assertLess(candidate["projection"], control["projection"])
        self.assertEqual(candidate["typedSnapshot"], control["typedSnapshot"])
        self.assertEqual(candidate["frames"], control["frames"])

    def test_full_evidence_savings(self):
        """Compare all trials for optimizations after trace deferral."""
        for baseline, candidate in (
            ("read-state-control", "read-normalized"),
            ("read-engine-control", "read-engine"),
            ("read-engine-control-repeat", "read-engine-repeat"),
            ("read-value-control", "read-values"),
            ("read-value-control-repeat", "read-values-repeat"),
            ("read-storage-control", "read-storage"),
            ("read-storage-control-repeat", "read-storage-repeat"),
            ("read-blocks-control", "read-blocks"),
            ("read-blocks-control-repeat", "read-blocks-repeat"),
            ("read-sku-control", "read-sku-current"),
            ("read-sku-control-repeat", "read-sku-current-repeat"),
        ):
            with self.subTest(candidate=candidate):
                before, after = (
                    order_placement.read_json(PROBE / name / "summary.json")["cases"][
                        "parallel"
                    ]["bytes"]["trials"]
                    for name in (baseline, candidate)
                )
                self.assertLess(max(after), min(before))

    def test_repeated_binaries(self):
        """Check fresh trials on identical builds, including the reverse-order comparison."""
        for original, repeat in (
            ("state-control", "state-control-repeat"),
            ("normalized", "engine-control"),
            ("read-normalized", "read-engine-control"),
            ("engine", "engine-repeat"),
            ("engine-control", "engine-control-repeat"),
            ("read-engine", "read-engine-repeat"),
            ("read-engine-control", "read-engine-control-repeat"),
            ("engine", "value-control"),
            ("read-engine", "read-value-control"),
            ("values", "values-repeat"),
            ("value-control", "value-control-repeat"),
            ("read-values", "read-values-repeat"),
            ("read-value-control", "read-value-control-repeat"),
            ("values", "storage-control"),
            ("read-values", "read-storage-control"),
            ("storage", "storage-repeat"),
            ("storage-control", "storage-control-repeat"),
            ("read-storage", "read-storage-repeat"),
            ("read-storage-control", "read-storage-control-repeat"),
            ("storage", "blocks-control"),
            ("read-storage", "read-blocks-control"),
            ("blocks", "blocks-repeat"),
            ("blocks-control", "blocks-control-repeat"),
            ("read-blocks", "read-blocks-repeat"),
            ("read-blocks-control", "read-blocks-control-repeat"),
            ("storage", "sku-control"),
            ("blocks", "sku-current"),
            ("read-storage", "read-sku-control"),
            ("read-blocks", "read-sku-current"),
            ("sku-control", "sku-control-repeat"),
            ("sku-current", "sku-current-repeat"),
            ("read-sku-control", "read-sku-control-repeat"),
            ("read-sku-current", "read-sku-current-repeat"),
        ):
            with self.subTest(repeat=repeat):
                first, second = (
                    order_placement.read_json(PROBE / name / "inputs.json")
                    for name in (original, repeat)
                )
                self.assertEqual(first["binaries"], second["binaries"])
                self.assertNotEqual(first["trials"], second["trials"])

    def test_normalization_attribution(self):
        """Separate entity normalization from computed fields and validation."""
        stage = order_placement.setup_stage
        prefix = "Cohesive.Transitions.Model."
        self.assertEqual(
            stage(prefix + "EntityDefinition.NormalizeStateValues(...)"),
            "stateNormalization",
        )
        self.assertEqual(
            stage(prefix + "EntityDefinition.ValidateStateValues(...)"),
            "stateValidation",
        )
        self.assertIsNone(
            stage(prefix + "EntityStateInterpreter.NormalizeStateValues(...)")
        )
        self.assertIsNone(
            stage(prefix + "EntityDefinition.NormalizeStateValuesCopy(...)")
        )

    def test_decision_controls(self):
        """Check where allocations fell without assuming independent controls add up."""
        before, after = (
            order_placement.read_json(PROBE / name / "costs" / "summary.json")
            for name in ("prepared", "decision")
        )
        self.assertGreater(before["decision"], before["projection"])
        self.assertLess(after["decision"], before["decision"] * 0.75)
        self.assertLess(after["frames"], before["frames"])
        for stage in (
            "projection",
            "construction",
            "typedSnapshot",
            "creationValidation",
        ):
            self.assertAlmostEqual(
                after[stage], before[stage], delta=before[stage] * 0.01
            )

    def test_invalid_transition_counters(self):
        """Reject mismatched revisions and incomplete per-operation measurements."""
        with TemporaryDirectory() as root:
            folder = shutil.copytree(PROBE / "prepared" / "costs", Path(root) / "costs")
            path = folder / "counters.json"
            counters = order_placement.read_json(path)
            with self.assertRaisesRegex(ValueError, "Invalid transition costs"):
                order_placement.cost_summary(folder, PROBE, "f" * 40)
            del counters["results"]["debit"]["project"]
            order_placement.dump(path, counters)
            with self.assertRaisesRegex(ValueError, "Invalid transition costs"):
                order_placement.cost_summary(folder, PROBE, counters["sdk"])

    def test_scheduler_sites(self):
        """Recognize both state-machine versions without charging trace events to scheduling."""
        group = order_placement.allocation_group
        engine = "Cohesive.Processes.Execution.ProcessReferenceInterpreter+Engine"
        for method in (".Run()", "+<RunAsync>d__1.MoveNext()", ".ResolveJoins()"):
            self.assertEqual(group(engine + method), "scheduler")
        self.assertEqual(group(engine + ".AddTrace()"), "interpreter")
        self.assertEqual(
            group("Cohesive.Execution.ExecutionSourceMap.ParseLocation()"), "sourceMap"
        )
        self.assertEqual(group("Unrelated.Engine.ResolveJoins()"), "other")

    def test_mismatched_profile(self):
        """Reject mixed SDK versions and a sample that cannot cover measured traffic."""
        source = NATIVE / "profile"
        with self.assertRaisesRegex(ValueError, "Changed placement profile"):
            order_placement.profile_summary(source, PROBE, "f" * 40)
        with TemporaryDirectory() as root:
            folder = shutil.copytree(source, Path(root) / "profile")
            record = read_trials(folder, ("sdk",))["sdk"]
            record["sites"] = record["sites"][:1]
            order_placement.save_profile(folder, "sdk", record)
            with self.assertRaisesRegex(ValueError, "do not cover"):
                order_placement.profile_summary(folder, PROBE, record["sdk"])
