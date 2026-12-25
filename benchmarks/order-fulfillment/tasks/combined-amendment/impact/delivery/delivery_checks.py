"""Independent C4 receiver assertions for an ordered schedule of committed moves."""

from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import impact_checks as c3
from impact_checks import prior, require

RETURN = ("Ready", "delta", ("all", "return"))


def validate(label, rows, order, expected, held=()):
    """Check exact destinations and facts, event identity, receiver deduplication and progress.

    Each scheduled move has a distinct origin/destination pair in this fixture.
    A missing recipient is allowed only while the bounded poll is still running.
    """
    wanted = {(a, b, "/moves/" + name) for a, b, names in expected for name in names}
    seen = set()
    acked = set()
    ids = {}
    for row in rows:
        body = row["body"]
        require(label + "/post", [row["method"], row["media"]], ["POST", "application/json"])
        require(label + "/json", isinstance(body, dict), True)
        pair = body.get("from"), body.get("to")
        channel = (*pair, row["path"])
        require(label + "/recipient", channel in wanted, True)
        key = row["key"]
        require(label + "/key", isinstance(key, str) and bool(key.strip()), True)
        require(label + "/stable", key, ids.setdefault(pair, key))
        require(label + "/unique", len(set(ids.values())), len(ids))
        require(label + "/payload", body, dict(eventId=key, orderId=order, partner="partner-b",
                                                 **{"from": pair[0], "to": pair[1]}))
        require(label + "/dedup", [row["fresh"], row["conflict"]], [channel not in seen, False])
        require(label + "/after-ack", channel in acked, False)
        seen.add(channel)
        if row["ack"]:
            acked.add(channel)
    pending = {target for target in wanted if target[2] in held}
    return seen == wanted and acked == wanted - pending


def settle(label, sink, order, moves, held=()):
    """Await the exact audience and a quiet window, failing on any unexpected attempt."""
    deadline = time.monotonic() + 12
    while True:
        rows = prior.first.trace(sink)
        if validate(label, rows, order, moves, held):
            time.sleep(.65)
            rows = prior.first.trace(sink)
            require(label + "/settled", validate(label, rows, order, moves, held), True)
            return rows
        if time.monotonic() > deadline:
            raise prior.i7.prior.WrongObservation(label + "/deadline", moves, rows)
        time.sleep(.12)
