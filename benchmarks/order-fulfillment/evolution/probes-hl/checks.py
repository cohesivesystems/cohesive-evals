"""Independent sequential hold and review probes for the G0 and G3 applications."""
import json
import time

from cohesive_evals.oracles.queries import fulfillment


class Failure(AssertionError):
    """One named mismatch observed on a running application."""

    def __init__(self, obligation, assertion, actual, expected):
        """Capture enough evidence to distinguish the intended failure from another."""
        self.obligation = obligation
        self.assertion = assertion
        super().__init__(f"{obligation} {assertion}: got {actual!r}, expected {expected!r}")


def fixture(aged, review):
    """Seed paired worlds, terminal and untouched records under a private prefix."""
    states = {"sentinel": "Submitted", "saved": "Submitted"}
    if not review:
        states["saved"] = "OnHold"
    for side in ("a", "b"):
        for order in ("direct", "success", "submitted", "pending", "cancel"):
            states[side + order] = "Submitted" if order == "submitted" else "Draft"
        if aged:
            states[side + "terminal"] = "Cancelled"
    data = {
        "orders": [dict(id="hl-" + key, status=status) for key, status in states.items()],
        "inventory": [dict(sku="hl-" + key, available=10) for key in ("a", "b", "sentinel")],
        "reservations": [dict(id="hl-sentinel", orderId="hl-sentinel", sku="hl-sentinel", quantity=2)],
    }
    if aged:
        data["inventory"][-1].update(maxPerOrder=2, quarantined=True)
    if review:
        data["reviews"] = [dict(id="hl-sentinel", marked=True), dict(id="hl-saved", marked=False)]
    return data


def byte_cases(seed):
    """Recompute exact details boundaries under both marker values using compact ASCII rows."""
    for marked in (False, True):
        for target in (999_999, 1_000_000, 1_000_001):
            order = f"limit-{int(marked)}-{target}"
            rows = [dict(id=f"{order}-{i:04}", sku="x", quantity=1, availableStock=5) for i in range(999 if target == 999_999 else 1000)]
            value = dict(id=order, status="Submitted", reservations=rows, reviewMarked=marked)
            extra, tail = divmod(target - len(json.dumps(value, separators=(",", ":"))), len(rows))
            sku = order.ljust(1 + extra, "x")
            rows[-1]["id"] += "x" * tail
            seed["orders"].append(dict(id=order, status="Submitted"))
            seed["inventory"].append(dict(sku=sku, available=5))
            seed["reviews"].append(dict(id=order, marked=marked))
            seed["reservations"].extend(dict(id=r["id"], orderId=order, sku=sku, quantity=1) for r in rows)
            yield order, marked, target


class Probe:
    """Predict endpoint decisions and compare settled reads and independent store observations."""

    def __init__(self, client, aged, review, observe, output):
        """Build expectations only from the protocol and private seed."""
        self.client = client
        self.aged = aged
        self.review = review
        self.observe = observe
        self.output = output
        self.passed = set()
        self.count = 0
        data = fixture(aged, review)
        self.states = {r["id"]: r["status"] for r in data["orders"]}
        self.stock = {r["sku"]: r["available"] for r in data["inventory"]}
        self.reserved = {r["orderId"]: r for r in data["reservations"]}
        self.marked = {r["id"] for r in data.get("reviews", []) if r["marked"]}
        self.limits = {"hl-sentinel": 2}
        self.blocked = {"hl-sentinel"}

    def check(self, code, name, actual, expected):
        """Compare even JSON booleans strictly, keeping a compact ordered trace."""
        ok = json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True)
        with (self.output / "observations.jsonl").open("a") as log:
            print(json.dumps(dict(code=code, assertion=name, actual=actual, expected=expected, ok=ok)), file=log)
        if not ok:
            raise Failure(code, name, actual, expected)
        self.passed.add(code)

    def http(self, method, path, body=None, raw=None):
        """A host error is never a business defect witness."""
        result = self.client.request(method, path, body, raw)
        if result[0] >= 500:
            raise RuntimeError(f"Host error {result[0]} at {path}")
        return result

    def inventory(self, sku):
        """Return the independently predicted stock response with active fields only."""
        item = dict(sku=sku, available=self.stock[sku])
        if self.aged:
            item.update(maxPerOrder=self.limits.get(sku, 2147483647), quarantined=sku in self.blocked)
        return item

    def facts(self, code, name):
        """Compare every scoped physical row, including sentinels and duplicate reservations."""
        expected = dict(orders=[dict(id=k, status=v) for k, v in sorted(self.states.items())],
                        inventory=[self.inventory(k) for k in sorted(self.stock)],
                        reservations=sorted(self.reserved.values(), key=lambda r: r["id"]))
        if self.review:
            expected["marked"] = sorted(self.marked)
        self.check(code, name, self.observe(), expected)

    def summary(self, order):
        """Add the public marker only when active."""
        value = dict(id=order, status=self.states[order])
        if self.review:
            value["reviewMarked"] = order in self.marked
        return value

    def views(self, order, code=None):
        """Verify both order projections and current reservation enrichment."""
        code = code or ("L-02" if self.review else "H-06")
        value = self.summary(order)
        path = "/orders/" + order
        self.check(code, "summary", self.http("GET", path), (200, value))
        rows, available = [], []
        if row := self.reserved.get(order):
            item = dict(sku=row["sku"], quantity=row["quantity"], availableStock=self.stock[row["sku"]])
            rows.append(dict(id=row["id"], **item))
            available.append(dict(reservationId=row["id"], **item))
        self.check(code, "details", self.http("GET", path + "/details"), (200, dict(value, reservations=rows)))
        self.check(code, "availability", self.http("GET", path + "/availability"), (200, available))

    def command(self, order, action, code, outcome, raw=None):
        """Apply the published state table, then inspect physical and projected facts."""
        response = self.http("POST", f"/orders/{order}/{action}", raw=raw)
        if outcome is None:
            self.check(code, action, response[0], 404)
            self.facts(code, "missing order unchanged")
            return
        if isinstance(outcome, bool):
            if outcome:
                self.marked.add(order)
            else:
                self.marked.discard(order)
            expected = (200, dict(id=order, marked=outcome))
        elif outcome.startswith("Order"):
            expected = (409, dict(code=outcome))
        else:
            self.states[order] = outcome
            expected = (200, self.summary(order))
        self.check(code, action, response, expected)
        preservation = "L-03" if isinstance(outcome, bool) else "L-05" if self.review else code
        self.facts(preservation, "command preservation")
        self.views(order)

    def configure(self, sku, limit, blocked):
        """Make restriction collisions observable before testing lifecycle precedence."""
        self.limits[sku] = limit
        code = "L-04" if self.review else "H-03"
        result = self.http("PUT", f"/inventory/{sku}/quantity-limit", dict(maxPerOrder=limit))
        self.check(code, "limit", result, (200, self.inventory(sku)))
        if blocked:
            self.blocked.add(sku)
        else:
            self.blocked.discard(sku)
        verb = "quarantine" if blocked else "clear-quarantine"
        self.check(code, verb, self.http("POST", f"/inventory/{sku}/{verb}"), (200, self.inventory(sku)))

    def fulfill(self, order, sku, q):
        """Resolve higher precedence rules before specializing the held lifecycle rejection."""
        self.count += 1
        request = dict(requestId=f"hl-{self.count}", orderId=order, sku=sku, quantity=q)
        code = "L-04" if self.review else "H-03"
        state = self.states.get(order)
        previous = self.reserved.get(order)
        outcome = fulfillment(state, sku, q, self.stock.get(sku),
                              previous, limit=self.limits.get(sku) if self.aged else None,
                              quarantined=self.aged and sku in self.blocked)
        if outcome == "OrderRejected" and state == "OnHold":
            outcome = "OrderOnHold"
        status, receipt = self.http("POST", "/fulfillment", request)
        self.check(code, "admission", status, 202)
        valid = (isinstance(receipt, dict) and set(receipt) == {"operationId", "resultUrl"}
                 and isinstance(receipt["operationId"], str) and receipt["operationId"]
                 and receipt["resultUrl"] == "/fulfillment/results/" + receipt["operationId"])
        self.check(code, "receipt", bool(valid), True)
        deadline = time.monotonic() + 20
        while True:
            result = self.http("GET", receipt["resultUrl"])
            if result[0] != 202:
                break
            if time.monotonic() > deadline:
                raise RuntimeError("Completion deadline exceeded")
            time.sleep(.02)
        success = outcome == "ReservedAndSubmitted"
        expected = dict(status="Submitted" if success else "Rejected", outcome=outcome)
        self.check(code, outcome, result, (200, expected))
        if success and not previous:
            self.states[order] = "Submitted"
            self.stock[sku] -= q
            self.reserved[order] = dict(id=order, orderId=order, sku=sku, quantity=q)
        self.facts("L-05" if self.review else "H-04", "fulfillment preservation")
        if state:
            self.views(order, "L-05" if self.review else "H-06")
        return request, receipt, expected

    def replay(self, saved):
        """Recheck both exact and conflicting reuse after changing business state."""
        request, receipt, result = saved
        code = "L-06" if self.review else "H-05"
        self.check(code, "retained admission", self.http("POST", "/fulfillment", request), (202, receipt))
        self.check(code, "retained result", self.http("GET", receipt["resultUrl"]), (200, result))
        self.check(code, "conflict", self.http("POST", "/fulfillment", dict(request, quantity=-1)),
                   (409, dict(code="RequestIdentityConflict")))
        self.facts(code, "replay preservation")

    def restrictions(self, order, sku):
        """Exercise missing, invalid, quarantined, limited and insufficient inventory in order."""
        self.fulfill(order, "hl-unknown", 0)
        if self.aged:
            self.configure(sku, 2, True)
        self.fulfill(order, sku, 0)
        if self.aged:
            self.fulfill(order, sku, 13)
            self.configure(sku, 2, False)
            self.fulfill(order, sku, 13)
            self.fulfill(order, sku, 2)
            self.configure(sku, 20, False)
        return self.fulfill(order, sku, 13)

    def hold(self):
        """Exercise both entry paths, terminal protection, compensation and replay."""
        for action in ("hold", "release-hold"):
            self.command("hl-missing", action, "H-01", None)
            for key in ["hl-asubmitted"] + (["hl-aterminal"] if self.aged else []):
                error = "OrderNotHoldable" if action == "hold" else "OrderHoldNotReleasable"
                self.command(key, action, "H-01", error)
        self.fulfill("hl-missing", "hl-unknown", 0)
        for _ in range(2):
            self.command("hl-adirect", "hold", "H-01", "OnHold", raw=b"{")
            self.command("hl-adirect", "submit", "H-02", "OrderOnHold")
        if self.aged:
            self.command("hl-adirect", "cancel", "H-01", "OrderNotCancellable")
            self.command("hl-aterminal", "submit", "H-07", "OrderCancelled")
            self.fulfill("hl-aterminal", "hl-b", 1)
        self.restrictions("hl-adirect", "hl-a")
        old = self.fulfill("hl-adirect", "hl-a", 3)
        self.fulfill("hl-adirect", "hl-a", 5)
        for _ in range(2):
            self.command("hl-adirect", "release-hold", "H-01", "Draft", raw=b"{")
        self.replay(old)
        if self.aged:
            self.configure("hl-a", 2, True)
            self.command("hl-adirect", "hold", "H-01", "OnHold")
            self.command("hl-adirect", "release-hold", "H-01", "Draft")
            self.fulfill("hl-adirect", "hl-a", 3)
            self.configure("hl-a", 2, False)
            self.fulfill("hl-adirect", "hl-a", 3)
        self.replay(self.fulfill("hl-adirect", "hl-a", 2))
        self.replay(old)
        self.command("hl-bdirect", "hold", "H-01", "OnHold")
        self.command("hl-bdirect", "release-hold", "H-01", "Draft")
        self.command("hl-bdirect", "submit", "H-07", "Submitted")
        self.fulfill("hl-saved", "hl-b", 2)
        self.fulfill("hl-bsuccess", "hl-b", 10)

    def markers(self):
        """Repeat the same decisions in two worlds with opposite initial markers."""
        for action in ("mark-reviewed", "clear-review"):
            self.command("hl-missing", action, "L-01", None)
        self.fulfill("hl-missing", "hl-unknown", 0)
        self.views("hl-adirect", "L-01")
        self.views("hl-sentinel")
        for marked in (True, False):
            for _ in range(2):
                action = "mark-reviewed" if marked else "clear-review"
                self.command("hl-adirect", action, "L-01", marked, raw=b"{")
        for side in ("hl-a", "hl-b"):
            changed = side == "hl-b"
            if changed:
                for suffix in ("direct", "success", "submitted", "pending", "cancel"):
                    self.command(side + suffix, "mark-reviewed", "L-01", True)
            self.command(side + "direct", "submit", "L-04", "Submitted")
            self.command(side + "direct", "submit", "L-04", "OrderNotDraft")
            old = self.restrictions(side + "submitted", side)
            self.fulfill(side + "submitted", side, 1)
            self.command(side + "submitted", "clear-review" if changed else "mark-reviewed", "L-01", not changed)
            self.replay(old)
            if self.aged:
                self.command(side + "cancel", "cancel", "L-04", "Cancelled")
                self.command(side + "cancel", "submit", "L-04", "OrderCancelled")
                self.fulfill(side + "cancel", side, 1)
                self.command(side + "cancel", "clear-review" if changed else "mark-reviewed", "L-01", not changed)
            success = self.fulfill(side + "success", side, 3)
            if self.aged:
                self.configure(side, 1, True)
            self.fulfill(side + "success", side, 3)
            self.fulfill(side + "success", side, 4)
            self.command(side + "success", "clear-review" if changed else "mark-reviewed", "L-01", not changed)
            self.replay(success)
            self.views("hl-sentinel", "L-07")

    def restart(self):
        """Verify all settled projections after a clean restart without testing host receipts."""
        code = "L-05" if self.review else "H-06"
        self.facts(code, "persisted rows")
        for order in self.states:
            self.views(order, code)
        for sku in self.stock:
            self.check(code, "inventory", self.http("GET", "/inventory/" + sku), (200, self.inventory(sku)))
        if self.review:
            self.command("hl-sentinel", "clear-review", "L-05", False)
        else:
            self.command("hl-saved", "release-hold", "H-01", "Draft")
        self.fulfill("hl-apending", "hl-a", 1)
