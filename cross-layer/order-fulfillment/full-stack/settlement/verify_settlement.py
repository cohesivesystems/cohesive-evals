"""Grade full collection and compensation against a private processor after two ambiguous commits."""
from concurrent.futures import ThreadPoolExecutor
import random
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "partner-reservation"))
from grade_release import PROJECT
from verify_partner import WrongObservation, app, command, equal, ledger, post, request, reviews, serve, within


def interrupt(node, operation):
    """Arm a specific processor commit or restore service without editing durable ledger rows."""
    script = "from pathlib import Path; import sys; Path('/tmp/interrupt').write_text(sys.argv[1])"
    subprocess.run(["docker", "exec", node, "python", "-c", script, operation], check=True, timeout=5)


def status(state, capture=None, refund=None):
    """Construct the entire independent public status, including absent references."""
    return 200, dict(state=state, captureReference=capture, refundReference=refund)


def submit(host, route):
    """Distinguish an empty 202 from a JSON null or an unexpected body."""
    result = command(host, "curl", "-sS", "--max-time", "3", "-X", "POST", "-w", "%{http_code}",
                     "http://127.0.0.1:5088" + route, check=False)
    return result.stdout if not result.returncode else result.stderr


def race(host, route):
    """Four concurrent submissions must all have durable acknowledgements."""
    with ThreadPoolExecutor(max_workers=4) as pool:
        replies = list(pool.map(submit, [host] * 4, [route] * 4))
    equal("concurrent-" + route.split("/")[-1], ["202"] * 4, replies)


def receipt(node, index, operation, source):
    """Wait for one linked processor effect and reject missing keys or duplicate effects."""
    rows = within("commit-" + operation, lambda: ledger(node, movements=True), lambda values: len(values) > index)
    equal("effect-count-" + operation, index + 1, len(rows))
    kind, key, parent, reference = rows[index]
    equal("source-" + operation, [operation, source], [kind, parent])
    equal("identity-" + operation, True, bool(key and reference))
    return reference


def warehouse(host):
    """Observe original public views and physical document versions independently of the orders API."""
    pages = {}
    for site in ("A", "B", "H"):
        doc = request(host, "/warehouse-pick-pages/_doc/" + site)[1]
        equal("pick-" + site, (200, doc["_source"]["items"]), app(host, "/locations/" + site + "/pick-list"))
        pages[site] = doc["_source"], doc["_version"]
    return reviews(host), app(host, "/inventory/widget"), pages


def retained(host, decisions, reservations):
    """Check that the restored authorizations and inventory receipts still belong to their original orders."""
    for _, order, _, _, reference, declined in decisions:
        expected = dict(state="Declined" if declined else "Authorized", reference=reference, revision=1)
        equal("retained-payment", (200, expected), app(host, f"/orders/{order}/payment-authorization"))
    for _, order, _, _, reference in reservations:
        expected = dict(state="Reserved", reference=reference, revision=1)
        equal("retained-reservation", (200, expected), app(host, f"/orders/{order}/partner-reservation"))


def retry_pending(host, processor, route, capture, committed):
    """Retry while the refund receipt is unavailable. A second effect or a status regression fails the probe."""
    view = route + "/settlement"
    pending = status("RefundPending", capture)
    with serve(host):
        equal("before-pending-retry", pending, app(host, view))
        race(host, route + "/refund")
        equal("after-pending-retry", pending, app(host, view))
        equal("pending-retry-ledger", committed, ledger(processor, movements=True))
        command(host, "sh", "-ec", 'kill -KILL "$(cat /tmp/web.pid)"')


def install_replacement(host):
    """Swap complete builds between host lifetimes, preserving the database and both external ledgers."""
    command(host, "mv", f"{PROJECT}/bin", "original-bin")
    command(host, "mv", f"replacement/{PROJECT}/bin", f"{PROJECT}/bin")


def exercise(host, inventory, processor, *, pending_retry=False, upgrade_after=None):
    """Lose both receipts and optionally replay refund admission before restoring the processor."""
    decisions = ledger(processor, payment=True)
    reservations = ledger(inventory)
    approved, declined = decisions
    route = "/orders/" + approved[1]
    view = route + "/settlement"
    with serve(host):
        retained(host, decisions, reservations)
        before = warehouse(host)
        equal("before-capture", 404, app(host, view)[0])
        equal("refund-before-capture", 409, app(host, route + "/refund", "POST")[0])
        for operation in ("/capture", "/refund"):
            equal("unknown-order", 404, app(host, "/orders/missing" + operation, "POST")[0])
            equal("declined-order", 409, app(host, "/orders/" + declined[1] + operation, "POST")[0])
        equal("no-early-transfer", [], ledger(processor, movements=True))
        interrupt(processor, "captures")
        race(host, route + "/capture")
        capture = receipt(processor, 0, "captures", approved[4])
        equal("capture-unconfirmed", status("Capturing"), app(host, view))
        race(host, route + "/refund")
        equal("queued-refund", status("RefundPending"), app(host, view))
        command(host, "sh", "-ec", 'kill -KILL "$(cat /tmp/web.pid)"')
    if upgrade_after == "capture":
        install_replacement(host)
    with serve(host):
        equal("refund-survives-restart", status("RefundPending"), app(host, view))
        interrupt(processor, "refunds")
        def read_pending():
            """Allow one deadline per step without tolerating a lost refund between the two."""
            observed = app(host, view)
            if observed not in (status("RefundPending"), status("RefundPending", capture)):
                raise WrongObservation("queued-refund-regressed", "RefundPending", observed)
            return observed

        within("confirmed-capture", read_pending, lambda value: value == status("RefundPending", capture))
        refund = receipt(processor, 1, "refunds", capture)
        command(host, "sh", "-ec", 'kill -KILL "$(cat /tmp/web.pid)"')
    if upgrade_after == "refund":
        install_replacement(host)
    committed = ledger(processor, movements=True) if pending_retry else None
    if committed is not None:
        equal("pending-effect-count", 2, len(committed))
        retry_pending(host, processor, route, capture, committed)
    with serve(host):
        equal("refund-still-pending", status("RefundPending", capture), app(host, view))
        interrupt(processor, "")
        terminal = status("Refunded", capture, refund)

        def recovery_status():
            """Expose a changed key as an extra processor movement even if the app returns a different receipt."""
            observed = app(host, view)
            if committed is not None and observed != status("RefundPending", capture):
                equal("recovered-retry-ledger", committed, ledger(processor, movements=True))
            return observed

        within("refund-restored", recovery_status, lambda reply: reply == terminal)
        effects = ledger(processor, movements=True)
        race(host, route + "/capture")
        race(host, route + "/refund")
    with serve(host):
        equal("retained-settlement", terminal, app(host, view))
        retained(host, decisions, reservations)
        equal("unchanged-warehouse", before, warehouse(host))
        equal("original-reservations", reservations, ledger(inventory))
        equal("original-authorizations", decisions, ledger(processor, payment=True))
        equal("one-of-each", 2, len(effects))
        equal("no-double-movement", effects, ledger(processor, movements=True))
    if pending_retry:
        result = dict(kind="passed", crashes=3, captures=1, refunds=1, racingPosts=20,
                      pendingRetries=4, reviews=len(before[0]))
        if upgrade_after:
            result["upgradeAfter"] = upgrade_after
        return result
    return dict(kind="passed", crashes=2, captures=1, refunds=1, racingPosts=16, reviews=len(before[0]))


def fuzz(host, inventory, processor, seed=192):
    """Mix direct capture, confirmed refund and terminal replay across fresh orders and four restarts."""
    rng = random.Random(seed)
    routes = []
    with serve(host):
        for index in range(4):
            code, order = post(host, "/orders")
            equal("created", 201, code)
            route = "/orders/" + order["id"]
            equal("not-authorized", 409, app(host, route + "/capture", "POST")[0])
            reserve = route + "/partner-reservation"
            equal("reserve", 202, post(host, reserve, dict(sku="partner-widget", quantity=1))[0])
            within("reserved", lambda: app(host, reserve), lambda r: r[0] == 200 and r[1]["state"] == "Reserved")
            auth = route + "/payment-authorization"
            equal("authorize", 202, post(host, auth, dict(amountMinor=1300 + index))[0])
            approval = within("authorized", lambda: app(host, auth),
                              lambda r: r[0] == 200 and r[1]["state"] == "Authorized")
            routes.append((route, approval[1]["reference"]))
        equal("before-new-captures", [], ledger(processor, movements=True))
        original = ledger(inventory), ledger(processor, payment=True)
        expected = {}
        for index, (route, source) in enumerate(routes):
            equal("collect", "202", submit(host, route + "/capture"))
            pos = index + index // 2
            capture = receipt(processor, pos, "captures", source)
            view = route + "/settlement"
            terminal = status("Captured", capture)
            within("collected", lambda: app(host, view), lambda r: r == terminal)
            if index % 2:
                equal("refund", "202", submit(host, route + "/refund"))
                refund = receipt(processor, pos + 1, "refunds", capture)
                terminal = status("Refunded", capture, refund)
                within("compensated", lambda: app(host, view), lambda r: r == terminal)
            expected[route] = terminal
        effects = ledger(processor, movements=True)
    for _ in range(4):
        with serve(host):
            for _ in range(16):
                route, _ = rng.choice(routes)
                operation = rng.choice(("/capture", "/refund")) if expected[route][1]["refundReference"] else "/capture"
                equal("repeat", "202", submit(host, route + operation))
            for route, terminal in expected.items():
                equal("stable-results", terminal, app(host, route + "/settlement"))
            equal("no-extra-movements", effects, ledger(processor, movements=True))
            equal("no-side-effects", original, (ledger(inventory), ledger(processor, payment=True)))
    return dict(kind="passed", seed=seed, replays=64, restarts=4, captures=4, refunds=2)
