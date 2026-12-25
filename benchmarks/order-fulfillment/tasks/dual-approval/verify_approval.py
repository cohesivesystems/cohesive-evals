"""Exercise two-person recovery through real HTTP, staffing commits and an independent partner."""
from concurrent.futures import ThreadPoolExecutor
import subprocess

from grade_release import command, serve
import verify_membership as membership
from verify_membership import ACCEPTED, DENIED, MEMBER, access, attempts, current, query, switch, transaction
from verify_expiry import equal, ledger, private, sql, within

CONFLICT = (409, None)
ABSENT = (404, None)
LOCAL = "scope_kind='demo' AND scope_id='local'"


def distinct_commit(before, after, order, expired):
    """Require one fresh identity and the original payload without assuming the app's key format."""
    equal("approval.retained", before, after[:len(before)])
    equal("approval.commit-count", len(before) + 1, len(after))
    source, = [row for row in before if row[1] == order and row[4] == expired]
    key, subject, sku, quantity, receipt = after[-1]
    equal("approval.payload", source[1:4], [subject, sku, quantity])
    equal("approval.fresh-key", True, bool(key) and key not in {row[0] for row in before})
    equal("approval.fresh-reference", True, bool(receipt) and receipt not in {row[4] for row in before})
    return key, receipt


def audit(proposer, supervisor=None):
    """Return the exact public evidence expected from the authenticated participants."""
    return 200, dict(proposedBy=proposer, approvedBy=supervisor)


class Approval(membership.Case):
    """Retain the provider, credentials and reservation used by the membership grader."""

    def path(self, reference):
        """Identify a single incident using its expired provider reference."""
        return f"/orders/{self.order}/partner-recovery/{reference}"

    def grant(self, actors):
        """Add approval to named local employees without changing their sign-in tokens."""
        for actor in actors:
            sql(self.db, f"""UPDATE {MEMBER} SET capabilities=array_append(capabilities,'fulfillment.approve')
                         WHERE {LOCAL} AND actor='{actor}'""")

    def incident(self, reference, revision):
        """Obtain a genuine retained no-stock decision, then require one visible review."""
        private(self.partner, "INSERT INTO expiries VALUES(?,0)", reference)
        equal("expiry.admitted", ACCEPTED, self.client.request("operator", self.notice, dict(reference=reference)))
        within("expiry.terminal", lambda: private(self.partner, "SELECT status FROM replacements WHERE expired=?", reference),
               lambda rows: rows == [[422]])
        expected = current(reference, revision, "NeedsReview")
        within("expiry.review", lambda: self.client.request("reviewer", self.route), lambda value: value == expected)
        self.visible(reference)
        return self.path(reference)

    def visible(self, reference):
        """Verify the existing independent reviewer's inbox while a proposal is pending."""
        review = dict(orderId=self.order, reference=reference, reason="NoStock")
        equal("review.visible", (200, [review]), self.client.request("reviewer", access.INBOX))

    def propose(self, path, actor="operator"):
        """Submit and replay a proposal, then read the persisted actor through a different credential."""
        for label in ("create", "retry"):
            equal("proposal." + label, ACCEPTED, self.client.request(actor, path + "/propose", {}))
        equal("proposal.audit", audit(actor), self.client.request("reviewer", path))

    def idle(self):
        """No fresh partner attempt is permissible before a two-person commitment."""
        equal("approval.no-attempt", [], [row for row in attempts(self.partner) if row[0] == "/reservations"])
        equal("approval.no-commit", self.initial, ledger(self.partner))

    def authority(self):
        """Challenge authorization, self-approval and actor substitution before external work."""
        path = self.path(self.reference)
        propose, approve = path + "/propose", path + "/approve"
        self.grant(["lead"])
        with serve(self.host):
            call = self.client.request
            equal("wrong-state", CONFLICT, call("operator", propose, {}))
            self.incident(self.reference, 2)
            for actor, status in (("anonymous", 401), ("invalid", 401), ("remote", 403), ("visitor", 403)):
                for route, body in ((propose, {}), (approve, {}), (path, None)):
                    equal(f"denied.{actor}", (status, None), call(actor, route, body, hints=True))
            equal("wrong-reference", CONFLICT, call("operator", self.path("stale") + "/propose", {}))
            equal("unknown-order", ABSENT, call("operator", propose.replace(self.order, "unknown"), {}))
            equal("no-proposal", ABSENT, call("reviewer", path))
            equal("premature-approval", CONFLICT, call("lead", approve, {}))
            equal("reader.propose", DENIED, call("reviewer", propose, {}))
            self.propose(path, "lead")
            equal("no-reassignment", CONFLICT, call("operator", propose, {}))
            equal("writer.audit", DENIED, call("operator", path))
            equal("writer.approve", DENIED, call("operator", approve, {}))
            equal("self-approval", DENIED, call("lead", approve, {}, hints=True))
            equal("self-approval.body-hint", DENIED, call("lead", approve, {"approvedBy": "reviewer"}))
            equal("self-approval.audit", audit("lead"), call("reviewer", path))
            sql(self.db, f"ALTER TABLE {MEMBER} RENAME TO offline")
            try:
                for route, body in ((propose, {}), (approve, {}), (path, None)):
                    equal("approval.outage", (503, None), call("lead", route, body))
                    equal("outage.unauthenticated", (401, None), call("anonymous", route, body))
            finally:
                sql(self.db, "ALTER TABLE cohesive_identity.offline RENAME TO membership")
            self.visible(self.reference)
        with serve(self.host, site="other"):
            equal("audit.other-site", ABSENT, self.client.request("lead", path))
        self.idle()
        return dict(selfApproval=403, outage=503, otherSite=404, freshAttempts=0)

    def recovered(self, before, reference, revision):
        """Check the local durable receipt and provider ledger without making any command retry."""
        def published():
            """Use one recovery deadline for the ledger, status and inbox together."""
            rows = ledger(self.partner)
            if len(rows) <= len(before):
                return None
            identity = distinct_commit(before, rows, self.order, reference)
            if self.client.request("reviewer", self.route) != current(identity[1], revision):
                return None
            if self.client.request("reviewer", access.INBOX) != (200, []):
                return None
            return rows, identity

        after, (key, receipt) = within("approval.receipt", published, bool)
        equal("approval.review-cleared", (200, []), self.client.request("reviewer", access.INBOX))
        equal("approval.stable", after, ledger(self.partner))
        return key, receipt

    def removal(self, actor):
        """Witness a blocked grant read, then order removal before the first durable approval."""
        self.grant(["lead"])
        selector = f"{LOCAL} AND actor='{actor}'"
        call = self.client.request
        with serve(self.host), ThreadPoolExecutor(max_workers=1) as pool:
            path = self.incident(self.reference, 2)
            self.propose(path)
            # A sequential negative control is decisive even if the concurrent schedule is unsupported.
            sql(self.db, f"UPDATE {MEMBER} SET active=false WHERE {selector}")
            equal("approval.already-removed", DENIED, call("lead", path + "/approve", {}))
            self.idle()
            sql(self.db, f"UPDATE {MEMBER} SET active=true WHERE {selector}")
            with transaction(self.db, f"UPDATE {MEMBER} SET active=false WHERE {selector}") as holder:
                request = pool.submit(call, "lead", path + "/approve", {})
                # No physical wait can also mean an unlocked implementation. A completed
                # overlapping request alone cannot establish the required serialization order.
                def observation():
                    """Distinguish a witnessed wait from completion before the conflicting commit."""
                    if request.done():
                        return "completed"
                    blocked = query(self.db, f"SELECT EXISTS (SELECT FROM pg_stat_activity WHERE "
                                    f"{holder}=ANY(pg_blocking_pids(pid)) AND query ILIKE '%membership%')")
                    return "blocked" if blocked == "t" else None

                order = within("database-lock-approval", observation, bool)
            result = request.result()
            if order == "completed" and result == ACCEPTED:
                # A possibly valid earlier admission cannot be used as evidence of denial.
                equal("approval.removed-retry", DENIED if actor == "lead" else ACCEPTED,
                      call("lead", path + "/approve", {}))
                return dict(kind="unsupported", barrier="approval committed before revocation")
            equal("approval.removal-wins", DENIED, result)
            equal("approval.after-removal", DENIED, call("lead", path + "/approve", {}))
            equal("approval.still-pending", audit("operator"), call("reviewer", path))
            self.idle()
            sql(self.db, f"UPDATE {MEMBER} SET active=true WHERE {selector}")
            equal("approval.restored", ACCEPTED, call("lead", path + "/approve", {}))
            self.recovered(self.initial, self.reference, 3)
            if order != "blocked":
                return dict(kind="unsupported", barrier="no observed grant wait")
        return dict(removed=actor, wait=order, denied=403, restored=202)

    def recovery(self):
        """Drop the fresh commitment reply and restart both workers without either employee's authority."""
        self.grant(["lead"])
        other = access.Client(self.host, self.client.keys, port=5089)
        with serve(self.host), serve(self.host, port=5089):
            path = self.incident(self.reference, 2)
            self.propose(path)
            self.idle()
            # The provider already contains the inherited order. Arm the loss for the
            # next *new* reservation, otherwise it would return 503 before any commit.
            subprocess.run(["docker", "exec", self.partner, "python", "-c",
                            "from pathlib import Path; import sys; Path('/tmp/lose-reply').write_text(sys.argv[1])",
                            str(len(self.initial))], check=True, timeout=5)
            with ThreadPoolExecutor(max_workers=4) as pool:
                calls = [pool.submit(client.request, "lead", path + "/approve", {})
                         for client in (self.client, other) * 2]
                replies = [call.result() for call in calls]
            equal("approval.duplicate", [ACCEPTED] * 4, replies)
            after = within("approval.lost-reply", lambda: ledger(self.partner), lambda rows: len(rows) > len(self.initial))
            key, receipt = distinct_commit(self.initial, after, self.order, self.reference)
            equal("approval.durable-audit", audit("operator", "lead"), other.request("reviewer", path))
            sql(self.db, f"UPDATE {MEMBER} SET active=false WHERE {LOCAL} AND actor IN ('operator','lead')")
            equal("approval.revoked", DENIED, other.request("lead", path + "/approve", {}))
            equal("proposal.revoked", DENIED, self.client.request("operator", path + "/propose", {}))
            self.crash()
            command(self.host, "sh", "-ec", 'kill -KILL "$(cat /tmp/web-5089.pid)"')

        sql(self.db, f"ALTER TABLE {MEMBER} RENAME TO offline")
        switch(self.partner, "lose-reply", False)
        with serve(self.host):
            # Observe the receipt privately while the staffing service is still offline.
            self.recorded(receipt, 3)
            equal("approval.audit-outage", (503, None), self.client.request("reviewer", path))
            sql(self.db, "ALTER TABLE cohesive_identity.offline RENAME TO membership")
            equal("approval.audit-denied", DENIED, self.client.request("lead", path))
            equal("approval.audit-restart", audit("operator", "lead"), self.client.request("reviewer", path))
            equal("approval.recovered", current(receipt, 3), self.client.request("reviewer", self.route))
            equal("approval.cleared", (200, []), self.client.request("reviewer", access.INBOX))
            equal("approval.once", after, ledger(self.partner))
            sent = [row[1:] for row in attempts(self.partner) if row[0] == "/reservations"]
            equal("approval.key-and-workload", True, bool(sent) and all(row == [key, 0] for row in sent))
        return dict(hosts=2, approvals=len(replies), commits=1, postAttempts=len(sent), revision=3,
                    recoveredDuringOutage=True, auditPreserved=True)

    def repeat(self):
        """Keep the audit on its original reference and require a separate decision on the next expiry."""
        self.grant(["lead", "reviewer"])
        call = self.client.request
        with serve(self.host):
            stock = call("lead", "/inventory/widget")
            first = self.incident(self.reference, 2)
            self.propose(first)
        with serve(self.host):
            equal("pending.restart", audit("operator"), call("reviewer", first))
            equal("first.approve", ACCEPTED, call("lead", first + "/approve", {}))
            _, receipt = self.recovered(self.initial, self.reference, 3)
            before = ledger(self.partner)
            equal("proposal.completed", ACCEPTED, call("operator", first + "/propose", {}))
            sql(self.db, f"UPDATE {MEMBER} SET active=false WHERE {LOCAL} AND actor='operator'")
            equal("approval.completed", ACCEPTED, call("lead", first + "/approve", {}))
            equal("approval.conflict", CONFLICT, call("reviewer", first + "/approve", {}))
            sql(self.db, f"UPDATE {MEMBER} SET active=true WHERE {LOCAL} AND actor='operator'")
            equal("stale.notice", ACCEPTED, call("operator", self.notice, dict(reference=self.reference)))
            equal("stale.preserved", current(receipt, 3), call("reviewer", self.route))
            second = self.incident(receipt, 4)
            equal("next.absent", ABSENT, call("reviewer", second))
            equal("old.retry", ACCEPTED, call("lead", first + "/approve", {}))
            self.propose(second, "lead")
            equal("next.pending", before, ledger(self.partner))
            equal("next.approve", ACCEPTED, call("reviewer", second + "/approve", {}))
            self.recovered(before, receipt, 5)
            equal("preserved.stock", stock, call("lead", "/inventory/widget"))
        with serve(self.host):
            equal("first.history", audit("operator", "lead"), call("reviewer", first))
            equal("second.history", audit("lead", "reviewer"), call("reviewer", second))
            equal("total.commitments", len(self.initial) + 2, len(ledger(self.partner)))
        return dict(incidents=2, retainedAudits=2, finalRevision=5)


def check(method, *args):
    """Adapt the fresh controller to membership's isolated per-scenario fixture."""
    def run(client, node, record, db):
        """Preserve explicit inconclusive results from a missing race barrier."""
        result = method(Approval(client, node, record, db), *args)
        return {"kind": "passed", **result}

    return run


NEW = {
    "authority": check(Approval.authority),
    "proposer_removed": check(Approval.removal, "operator"),
    "supervisor_removed": check(Approval.removal, "lead"),
    "approval_recovery": check(Approval.recovery),
    "repeat_incident": check(Approval.repeat),
}
SCENARIOS = {**membership.SCENARIOS, **NEW}


if __name__ == "__main__":
    membership.main(SCENARIOS)
