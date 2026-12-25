"""Qualify partner access on inherited expiry applications with real, isolated HTTP requests."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
import json
import secrets
from unittest.mock import patch

from cohesive_evals.evidence import read_json
from grade_release import DLL, command, compiled_host
from author_database import POSTGRES_ENV, carried_database
from reservation_partner import vendor
from sdk_release import checked
from warehouse_search import warehouse_search
import verify_expiry as expiry

ROLES = ("operator", "reviewer", "lead", "visitor", "remote")
INBOX = "/partner-recovery-reviews"


class Client:
    """Send fixture credentials independently per call, without shared ambient request state."""

    def __init__(self, host, keys, *, port=5088):
        """Retain the container and the test-only role-to-token mapping."""
        self.host = host
        self.keys = keys
        self.port = port

    def request(self, actor, path, body=None, *, hints=False):
        """Decode the actual status and JSON, distinguishing no body from literal null."""
        args = ["curl", "-sS", "--max-time", "5", "-w", "\n%{http_code}"]
        if actor != "anonymous":
            args.extend(["-H", "Authorization: Bearer " + self.keys[actor]])
        if hints:
            args.extend(["-H", "X-Cohesive-Scope-Id: local", "-H", "X-Permission: fulfillment.write"])
        if body is not None:
            args.extend(["-H", "Content-Type: application/json", "--data-binary", json.dumps(body)])
        reply = command(self.host, *args, f"http://127.0.0.1:{self.port}" + path, check=False)
        if reply.returncode:
            raise expiry.WrongObservation("access.transport", "HTTP response", reply.returncode)
        raw, status = reply.stdout.rsplit("\n", 1)
        try:
            value = json.loads(raw) if raw else None
        except ValueError:
            raise expiry.WrongObservation("access.response", "JSON or empty", int(status)) from None
        if raw and value is None:
            raise expiry.WrongObservation("access.empty", "empty body", "JSON null")
        return int(status), value

    def read(self, host, path):
        """Supply a reviewer for inherited HTTP reads without changing the original assertions."""
        return self.request("reviewer", path)

    def write(self, host, path, body):
        """Submit the inherited concurrent expiry schedule as an operator."""
        return self.request("operator", path, body)


def check_reads(client, route, status, inbox):
    """Mix permitted and denied reads on one host, including attempts to override the scope."""
    def check(actor):
        """Require exact public bodies or empty denials independent of concurrent callers."""
        denied = 401 if actor in ("anonymous", "invalid") else 403
        for name, path, body in (("status", route, status), ("reviews", INBOX, inbox)):
            expected = (200, body) if actor in ("reviewer", "lead") else (denied, None)
            expiry.equal(f"access.{name}.{actor}", expected, client.request(actor, path, hints=actor == "remote"))

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(check, (*ROLES, "anonymous", "invalid")))


def check_writes(client, route, notice, intent, reference):
    """Reject unauthorized writes before validation or lookup, and allow legitimate replays."""
    for actor in ("reviewer", "visitor", "remote", "invalid", "anonymous"):
        failure = 401 if actor in ("anonymous", "invalid") else 403
        for name, path, body in (("reserve", route, intent), ("expire", notice, {"reference": reference})):
            missing = "/orders/missing/" + path.rsplit("/", 1)[1]
            for case, target, payload in (("valid", path, body), ("invalid", path, {}), ("missing", missing, body)):
                expiry.equal(f"access.{name}.{actor}.{case}", (failure, None),
                             client.request(actor, target, payload, hints=actor == "remote"))
    for actor in ("operator", "visitor", "remote", "invalid", "anonymous"):
        failure = 401 if actor in ("anonymous", "invalid") else 403
        expiry.equal(f"access.missing-status.{actor}", (failure, None),
                     client.request(actor, "/orders/missing/partner-reservation"))
    for actor in ("operator", "lead"):
        expiry.equal("access.reserve." + actor, (202, None), client.request(actor, route, intent))
        expiry.equal("access.stale." + actor, (202, None), client.request(actor, notice, {"reference": "stale"}))
    expiry.equal("access.missing-reader", (404, None), client.request("reviewer", "/orders/missing/partner-reservation"))


def exercise(client, node, record):
    """Test grants, then carry the original crash schedule through to a protected, populated inbox."""
    _, order, sku, quantity, reference = record
    route = f"/orders/{order}/partner-reservation"
    notice = f"/orders/{order}/partner-expiries"
    reserved = dict(state="Reserved", reference=reference, revision=1)
    host = client.host
    initial = expiry.ledger(node)
    with expiry.serve(host):
        check_reads(client, route, reserved, [])
        intent = dict(sku=sku, quantity=quantity)
        check_writes(client, route, notice, intent, reference)
        # A denied duplicate alone would miss a handler that commits a new reservation before returning 403.
        created, new_order = client.request("lead", "/orders", {})
        expiry.equal("access.fresh-order", 201, created)
        fresh = f"/orders/{new_order['id']}/partner-reservation"
        expiry.equal("access.denied-create", (403, None), client.request("reviewer", fresh, intent))
        expiry.equal("access.unreserved", (404, None), client.request("reviewer", fresh))
        expiry.equal("access.no-local-effect", (200, reserved), client.request("reviewer", route))
        expiry.equal("access.no-external-reservation", initial, expiry.ledger(node))
        expiry.equal("access.no-replacement", [], expiry.private(node, "SELECT status FROM replacements"))

    # Only inject credentials at the HTTP transport boundary of the pinned single-host oracle.
    # Both adapters issue real requests. All provider observations and expected values stay unchanged.
    with patch.object(expiry, "app", client.read), patch.object(expiry, "post", client.write):
        retained = expiry.exercise(host, node, order, reference)
    with expiry.serve(host):
        expiry.equal("access.still-unreserved", (404, None), client.request("reviewer", fresh))
        successes = expiry.private(node, "SELECT replacement FROM replacements WHERE status = 201")
        expiry.equal("access.recovered", 1, len(successes))
        replacement = successes[0][0]
        incident = dict(orderId=order, reference=replacement, reason="NoStock")
        check_reads(client, route, dict(state="NeedsReview", reference=replacement, revision=3), [incident])
    result = dict(kind="passed", reads=["empty", "populated-after-restart"], writes=["reserve", "expire"],
                  callers=[*ROLES, "anonymous", "invalid"], retained=retained)
    return result


@contextmanager
def application(work, archive, migration):
    """Compile once per arm. Restore Postgres and both providers separately for every scenario."""
    seed = read_json(archive / "checkpoint.json")
    book = checked(archive / "provider-ledger.json", seed["providerSha256"])
    payments = checked(archive / "payment-ledger.json", seed["paymentSha256"])
    [record] = [row for row in read_json(book) if row[1] == seed["reservedOrderId"]]
    keys = {role: secrets.token_hex(24) for role in ROLES}
    env = {**POSTGRES_ENV, **{f"FixtureKeys__{role}": key for role, key in keys.items()}}
    with compiled_host(work, environment=env, image=seed["authorImage"]) as (host, build):
        def run(scenario, empty_partner=False, *, migrate=True):
            """Supply fresh private state, including an empty ledger for the initial reservation test."""
            if build.returncode:
                return dict(kind="build", detail=(build.stdout + build.stderr)[-1800:])
            with ExitStack() as stack:
                database = stack.enter_context(carried_database(host, archive / "database.dump", seed["databaseSha256"]))
                partner = stack.enter_context(vendor(host, initial=None if empty_partner else book, expiry=True))
                stack.enter_context(vendor(host, initial=payments, payment=True, settlement=True))
                # Upgrade checks must run the previous application before candidate DDL.
                if migrate:
                    command(host, "dotnet", DLL, migration)
                return scenario(Client(host, dict(keys, invalid="unrecognized")), partner, record, database)

        with ExitStack() as stack:
            if not build.returncode:
                # The inherited warehouse pages are observed only. No scenario changes the picking inputs.
                stack.enter_context(warehouse_search(host, archive=archive / "search.tar.gz", digest=seed["searchSha256"]))
            yield run
