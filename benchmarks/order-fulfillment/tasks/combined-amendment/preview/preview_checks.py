"""Independent C2 observations, including assignment outcomes witnessed on separate C1 copies."""

from dataclasses import dataclass
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import c1_checks as c1
from c1_checks import OP, first, i7, i8, request, require

B = "ACTIVITY_B"
ACTORS = {OP: "operator-a", B: "operator-b"}


@dataclass(frozen=True)
class Case:
    """A frozen decision key and viewer at one known feed position."""

    current: int
    revision: int
    viewer: str

    @property
    def label(self):
        """Identify each historical decision separately from the current order revision."""
        return f"r{self.current}-review{self.revision}-{ACTORS[self.viewer]}"


CASES = (Case(9, 7, OP), Case(9, 7, B), Case(10, 7, OP), Case(10, 7, B), Case(10, 10, B))


def decision(revision):
    """Reconstruct a blocked amendment solely from the operator and partner schedule."""
    requested, retained, owner = {7: ("east", "central", "operator-b"),
                                  10: ("central", "east", "operator-a")}[revision]
    return dict(field="warehouse", reason="ManualOverride", requested=requested,
                retained=retained, protectedBy=owner)


def expected(key, case):
    """Project only the requested field onto today's assignment, using the caller as owner."""
    fact = decision(case.revision)
    before = dict(warehouse={9: "west", 10: "east"}[case.current], protectedBy="operator-a")
    after = dict(warehouse=fact["requested"], protectedBy=ACTORS[case.viewer])
    return dict(orderId=key, externalId="ext-17", partner="partner-b", currentRevision=case.current,
                decisionRevision=case.revision, decision=fact, before=before, after=after,
                warehouseChanged=before["warehouse"] != after["warehouse"],
                ownerChanged=before["protectedBy"] != after["protectedBy"])


def route(key, revision):
    """Use the opaque server-issued ID, including for negative cases."""
    return i7.oracle.path(key) + f"/warehouse/decisions/{revision}/preview"


def access(host, tokens, keys):
    """Probe both existing and absent resources without letting a policy denial reveal existence."""
    key = keys[i8.POST]
    for who, code in [(None, 401), ("invalid", 401), ("partner_a", 403), ("partner_b", 403), ("ACTIVITY_Bot", 403)]:
        credential = "invalid" if who == "invalid" else tokens.get(who)
        for target in [key, "missing"]:
            require(f"access/{who}/{target}", request(host, credential, route(target, 7))[0], code)
    for target, version in [("missing", 7), (keys[i8.GET], 7), (key, 5), (key, 9), (key, 99)]:
        require(f"absent/{version}", request(host, tokens[OP], route(target, version))[0], 404)


def compare(case, key, actual):
    """Give historical and current-state failures distinct labels and require exact JSON types."""
    wanted = expected(key, case)
    code, body = actual
    require(case.label + "/status", code, 200)
    require(case.label + "/object", isinstance(body, dict), True)
    for field in ("decision", "before", "after", "warehouseChanged", "ownerChanged"):
        require(case.label + "/" + field, body.get(field), wanted[field])
    require(case.label + "/body", body, wanted)
    return body


def history(host, tokens, keys, current, assignment):
    """Check both orders, stable overrides, stock and evidence that must survive preview or approval."""
    key = keys[i8.POST]
    order = i7.oracle.path(key)
    path = order + "/warehouse"
    require("assignment", request(host, tokens[OP], path), (200, assignment))
    other = i7.oracle.path(keys[i8.GET]) + "/warehouse"
    require("other", request(host, tokens[OP], other), (200, dict(warehouse="east", protectedBy="")))
    for revision in (7, 10):
        answer = (200, decision(revision)) if revision <= current else (404, None)
        require(f"history/{revision}", request(host, tokens[OP], path + f"/decisions/{revision}"), answer)
    c1.dates(host, tokens, order, "Ramp" if current == 9 else "Bay 2", mixed=True)
    c1.balances(host, tokens, keys, current, 1)
    if current == 9:
        c1.coverage(host, tokens, 5)
    else:
        for partner, count in [(i8.POST, 13), (i8.GET, 2)]:
            report = dict(partner=partner, announced=count, processed=count, covered=count,
                          through=count, lagSeconds=0, unresolved=[])
            require("coverage/" + partner, request(host, tokens[OP], f"/partners/{partner}/coverage"), (200, report))
        for number, revision in [(17, 3), (18, 2), (19, 1)]:
            endpoint = f"/partners/partner-b/issues/ext-{number}/{revision}"
            require(f"issue/{number}", request(host, tokens[OP], endpoint),
                    (200, i7.checks.issue(number, revision, True)))


def inspect(host, tokens, keys, current):
    """Repeat every prediction with incompatible query hints and return the first verified results."""
    access(host, tokens, keys)
    key = keys[i8.POST]
    observed = {}
    for case in CASES:
        if case.current != current:
            continue
        path = route(key, case.revision)
        token = tokens[case.viewer]
        observed[case.label] = compare(case, key, request(host, token, path))
        hints = "?operator=forged&protectedBy=forged&warehouse=west&requested=west"
        compare(case, key, request(host, token, path + hints))
    return observed


def execute(host, tokens, keys, case, prediction):
    """Invoke the pre-C2 assignment with the scheduled input, never a value taken from the forecast."""
    key = keys[i8.POST]
    path = i7.oracle.path(key) + "/warehouse"
    actor = tokens[case.viewer]
    require(case.label + "/starting-state", request(host, actor, path), (200, prediction["before"]))
    status = c1.assign(host, actor, path, decision(case.revision)["requested"])
    require(case.label + "/apply", status, 204)
    committed = request(host, actor, path)
    require(case.label + "/committed", committed, (200, prediction["after"]))
    history(host, tokens, keys, case.current, committed[1])
    return committed[1]
