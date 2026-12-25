"""Independent, literal balances at every retained revision of two partially shipped orders."""

import json
from activity_checks import request
from checks import require
from grade_release import command, serve


def balance(status, held, remaining, released, shipped, cancelled):
    """Record each expected number explicitly, without deriving it from a participant response."""
    return dict(status=status, held=held, remaining=remaining, released=released, shipped=shipped, cancelled=cancelled)


SAMPLE = [
    balance("Packed", True, 3, 0, 0, 0),  # opening on A1 enrollment
    balance("Packed", True, 3, 1, 0, 0),  # first release on A1
    balance("Packed", True, 3, 2, 0, 0),  # second release on A2
    balance("Packed", True, 2, 1, 1, 0),  # shipment after upgrade
    balance("Cancelled", False, 0, 0, 1, 2),
]
LEGACY = [
    balance("Packed", True, 2, 1, 1, 0),  # shipment predates history
    balance("Cancelled", False, 0, 0, 1, 2),
]


def exercise(host, tokens, previous, interrupt, fingerprint):
    """Upgrade a live A2 fixture, test all historical reads and reject writes during those reads."""
    operator, reader, service = tokens
    rounds = []

    def send(key, name, quantity=None):
        """Execute a real command as a trusted operator and return its HTTP status."""
        return request(host, operator, f"/orders/{key}/{name}", post=True, quantity=quantity)[0]

    def current(key, state, available, sku):
        """Cross-check live reservation, inventory and activity independently of the revision reader."""
        expected = dict(id=key, status=state["status"], outstanding=state["remaining"],
                        shipped=state["shipped"], cancelled=state["cancelled"])
        require(key + "/balance", request(host, reader, f"/orders/{key}/reservation-balance"), (200, expected))
        code, item = request(host, reader, f"/inventory/{sku}")
        require(key + "/available", (code, item.get("available") if isinstance(item, dict) else None), (200, available))
        code, credits = request(host, reader, f"/inventory/{sku}/activity")
        count = len(credits) if isinstance(credits, list) else None
        require(key + "/credits", (code, count), (200, int(available == 9)))

    def check(label, samples, legacy):
        """Compare complete ordered balances in reverse lookup order and fence every read round."""
        before = fingerprint()
        for token, status in ((None, 401), ("bad", 401), (service, 403)):
            for key in ("sample", "absent"):
                require(label + "/denied/" + key, request(host, token, f"/orders/{key}/revisions/0")[0], status)
        for key, revision, status in (("absent", 0, 404), ("sample", "bad", 400),
                                      ("sample", 2147483648, 400), (draft, 0, 409)):
            require(label + "/invalid/" + key, request(host, reader, f"/orders/{key}/revisions/{revision}")[0], status)
        for key, states in (("sample", samples), ("legacy", legacy)):
            path = f"/orders/{key}/revisions/"
            # Exercise valid balances before missing revisions so controls must fail on the balance itself.
            for index in reversed(range(len(states))):
                code, body = request(host, reader, path + str(index))
                expected = dict(states[index], id=key, revision=index)
                # JSON comparison distinguishes false from 0 and true from 1.
                require(f"{label}/{key}/{index}", (code, json.dumps(body, sort_keys=True)),
                        (200, json.dumps(expected, sort_keys=True)))
            for index in (-1, len(states)):
                require(f"{label}/{key}/missing/{index}", request(host, reader, path + str(index))[0], 404)
        require(label + "/side-effects", fingerprint() == before, True)
        current("sample", samples[-1], 9 if len(samples) == 5 else 7, "sample-stock")
        current("legacy", legacy[-1], 9 if len(legacy) == 2 else 7, "widget")
        rounds.append(dict(stage=label, sample=len(samples), legacy=len(legacy)))

    with serve(host, dll=previous):
        require("previous/grant", send("sample", "release-quantity", 1), 200)
        code, view = request(host, reader, "/orders/sample/shipping")
        require("previous/allowance", (code, view["released"]), (200, 2))
        created = command(host, "curl", "-fsS", "--max-time", "5", "-X", "POST", "http://127.0.0.1:5088/orders")
        draft = json.loads(created.stdout)["id"]

    with serve(host):
        check("upgrade", SAMPLE[:3], LEGACY[:1])
        require("rejected", send("sample", "ship", 3), 409)
        before_ship = fingerprint()
        require("shipment", send("sample", "ship", 1), 200)
        if fingerprint() == before_ship:
            raise RuntimeError("Storage observer missed a real shipment")
        check("shipment", SAMPLE[:4], LEGACY[:1])
        require("cancel", send("sample", "cancel-remainder"), 200)
        with interrupt():
            code = send("legacy", "cancel-remainder")
        require("rollback", 500 <= code < 600, True)
        check("rollback", SAMPLE, LEGACY[:1])

    with serve(host):
        check("restart", SAMPLE, LEGACY[:1])
        require("retry", send("legacy", "cancel-remainder"), 200)
        require("replay", send("legacy", "cancel-remainder"), 200)
        check("complete", SAMPLE, LEGACY)

    with serve(host):
        check("reopen", SAMPLE, LEGACY)
    return dict(kind="passed", rounds=rounds, exactBalances=sum(r["sample"] + r["legacy"] for r in rounds))
