"""Verify failover with an intact or lost dispatch record against a separate payment ledger."""

from dataclasses import dataclass

from cohesive_evals.order_recovery_commit_loss import (
    check_lag,
    check_server_history,
    check_snapshot,
    check_worker,
    lag_signal,
)


@dataclass(frozen=True)
class PaymentCase:
    """Declare which checkpoint survived and whether the provider lost its key."""

    surviving_status: str
    evicted: bool = False

    @property
    def lookup(self):
        """A surviving dispatch requires reconciliation before another submission."""
        return self.surviving_status == "Dispatched"


CASES = {
    "receipt-only": PaymentCase("Dispatched"),
    "dispatch-lost": PaymentCase("Claimed"),
    "key-evicted": PaymentCase("Claimed", evicted=True),
}


def check_writes(row, case):
    """Require local success on each lost revision and the same older snapshot after promotion."""
    expected = (
        ["Acknowledged"]
        if case.lookup
        else ["Dispatched", "acquire", "renew", "Acknowledged"]
    )
    return check_missing_writes(row, expected)


def check_missing_writes(row, expected):
    """Check the exact mutations lost after a disconnected standby became primary."""
    start = row["start"]
    if start["exit"] != 79 or len(start["messages"]) != 1:
        raise ValueError("Missing worker exit after local commit")
    message = start["messages"][0]
    prior = row["cut"]["revision"]
    writes = message["writes"]
    if prior <= 0 or row["replica"] != row["cut"]:
        raise ValueError("Standby changed at promotion")
    if any(("lease" in w) == ("status" in w) for w in writes):
        raise ValueError("Ambiguous lease or checkpoint observation")
    if [w.get("lease", w.get("status")) for w in writes] != expected:
        raise ValueError("Wrong dispatch, lease or acknowledgement history")
    commits = set()
    for write in writes:
        # Reacquiring the same live lease replays the dispatch revision.
        # Renewal is the only lease operation that advances the revision here.
        if write.get("lease") == "acquire":
            if write["disposition"] != "Replayed" or write["revision"] != prior:
                raise ValueError("Lease reacquisition changed the dispatch revision")
            continue
        if write["disposition"] != "Applied" or write["revision"] != prior + 1:
            raise ValueError("Missing locally applied revision")
        if "lease" not in write:
            commit = write["commit"]
            if (
                not commit.startswith("operation-ledger-commit/")
                or commit in commits
                or write["prior"] != prior
            ):
                raise ValueError("Wrong payment commit identity or predecessor")
            commits.add(commit)
        prior += 1
    if row["local"]["revision"] != prior:
        raise ValueError("Local receipt revision differs from observed primary")
    return message["split"]


def check_case(row):
    """Check ownership, payment evidence, completion and side-effect-free terminal replay."""
    order = row["order"]
    case = CASES[order]
    split = check_writes(row, case)
    start, recovery, replay = (row[key] for key in ("start", "recovery", "replay"))
    if len({start["worker"], recovery["worker"], replay["worker"]}) != 3:
        raise ValueError("Expected three distinct workers")
    check_snapshot(
        order, row["local"], start["worker"], 1, payment="Acknowledged", terminal=False
    )
    check_snapshot(
        order,
        row["cut"],
        start["worker"],
        1,
        payment=case.surviving_status,
        terminal=False,
    )
    final = row["final"]
    check_snapshot(
        order,
        final,
        recovery["worker"],
        2,
        lookup=case.lookup,
        payment_attempts=1 if case.lookup else 2,
    )
    steps = ["Unsupported", "Applied"] if case.lookup else ["Applied"]
    if (
        check_worker(recovery, steps, final["revision"]) is not None
        or final["revision"] <= row["cut"]["revision"]
        or check_worker(replay, ["Replayed"], final["revision"]) is not None
        or row["after"] != final
    ):
        raise ValueError("Wrong recovery or terminal replay")
    first = ["reserve", "applied-reserve", "authorize", "applied-authorize"]
    second = ["found-authorize" if case.lookup else "authorize"]
    if case.evicted:
        second.append("applied-authorize")
    expected = first + second + ["book", "applied-book"]
    if (
        row["initial"] != first
        or row["completed"] != expected
        or row["ledger"] != expected
    ):
        raise ValueError("Wrong provider history or additional replay calls")
    return {
        "split": split,
        "localRevision": row["local"]["revision"],
        "promotedRevision": row["cut"]["revision"],
        "payment": row["cut"]["operations"]["authorize"]["status"],
        "terminal": final["terminal"],
        "attempts": final["operations"]["authorize"]["attempts"],
    }


def check_history(data, results):
    """Reconstruct the trial's provider effects from requests, independent of the SDK trace."""
    check_server_history(
        data, results, event="lag", verify=check_lag, signal=lag_signal
    )
    effects = []
    keys = set()
    for row in data["cases"]:
        order = row["order"]
        case = CASES[order]
        calls = row["requests"]
        if len(calls) != 4:
            raise ValueError("Unexpected HTTP request count")
        reserve, charge, retry, book = calls
        original = charge["key"]
        if retry["key"] != original or row["evicted"] != (
            original if case.evicted else None
        ):
            raise ValueError("Changed payment key or wrong eviction")
        # Number new effects in provider order. A hit must return the original
        # charge even when a second POST was necessary.
        first = len(effects) + 1
        expected = (
            (reserve, "POST", "reserve", False, first),
            (charge, "POST", "authorize", False, first + 1),
            (
                retry,
                "GET" if case.lookup else "POST",
                "authorize",
                not case.evicted,
                first + 1 + int(case.evicted),
            ),
            (book, "POST", "book", False, first + 2 + int(case.evicted)),
        )
        for call, method, action, hit, effect in expected:
            key = call["key"]
            if (
                not isinstance(key, str)
                or not key
                or call["method"] != method
                or call["action"] != action
                or call["hit"] is not hit
                or type(call["effect"]) is not int
                or call["effect"] != effect
            ):
                raise ValueError("Wrong HTTP method, provider hit or effect identity")
            if call is not retry:
                if key in keys:
                    raise ValueError("Key reused across provider operations")
                keys.add(key)
            if not hit:
                effects.append(f"{order}/{action}")
        results[order].update(
            paymentPosts=sum(c["method"] == "POST" for c in (charge, retry)),
            recoveryMethod=retry["method"],
            providerHit=retry["hit"],
            charges=len({charge["effect"], retry["effect"]}),
        )
    if data["effects"] != effects:
        raise ValueError("Provider ledger disagrees with the observed effects")
