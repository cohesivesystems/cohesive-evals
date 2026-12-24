"""Trusted C3 inputs and manually enumerated outcomes for each proposed move."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "preview"))
import preview_checks as prior
from preview_checks import i8, request, require

BASE = "http://127.0.0.1:8587/"
SCHEDULE = {9: ("base", "preferred", "split", "quiet", "base"), 10: ("base", "preferred", "base")}


def policy(profile):
    """Vary policy at startup independently of the sealed partner and operator timeline."""
    if profile not in SCHEDULE[9]:
        raise ValueError(profile)
    subscribers = [
        ("zone", "partner-b", True, None, "east"),
        ("all", "partner-b", True, None, None),
        ("wrong-partner", "partner-a", True, None, None),
        ("disabled", "partner-b", False, None, None),
        ("transfer", "partner-b", True, "east", "central"),
        ("return", "partner-b", True, "central", "east"),
        ("leaving", "partner-b", True, "west", None),
        ("reverse", "partner-b", True, "east", "west"),
    ]
    if profile == "preferred":
        subscribers[0] = ("zone", "partner-b", True, None, "central")
    if profile == "quiet":
        subscribers = subscribers[2:4]
    return dict(
        baseUrl=BASE,
        accounts={"partner-b": dict(required=["seal", "cold"], preferred="delta"),
                  "partner-a": dict(required=["seal"], preferred="ridge")},
        capabilities=dict(plain=[], harbor=["seal", "cold"], ridge=["cold"],
                          delta=["cold", "seal"] if profile == "preferred" else ["seal"]),
        routes=dict(east=["ridge", "delta"] if profile == "split" else ["harbor", "ridge", "delta"],
                    central=["ridge", "harbor", "plain"], west=["delta"]),
        subscribers=[{"id": name, "partner": partner, "enabled": enabled, "from": start, "to": end}
                     for name, partner, enabled, start, end in subscribers])


# These rows are a decision table, deliberately independent of the configuration parser.
READY = ("Ready", "harbor", ("all", "leaving", "zone"))
OUTCOMES = {
    ("base", 9, 7): READY,
    ("preferred", 9, 7): ("Ready", "delta", ("all", "leaving")),
    ("split", 9, 7): ("NoProvider", None, ()),
    ("quiet", 9, 7): ("Ready", "harbor", ()),
    ("base", 10, 7): ("NoMove", None, ()),
    ("preferred", 10, 7): ("NoMove", None, ()),
    ("base", 10, 10): ("Ready", "harbor", ("all", "transfer")),
    ("preferred", 10, 10): ("Ready", "harbor", ("all", "transfer", "zone")),
}
HARBOR = dict(provider="harbor", missing=[])
RIDGE = dict(provider="ridge", missing=["seal"])
PLAIN = dict(provider="plain", missing=["cold", "seal"])
DELTA = dict(provider="delta", missing=["cold"])
OFFERS = {
    ("base", "east"): [HARBOR, RIDGE, DELTA],
    ("preferred", "east"): [HARBOR, RIDGE, dict(provider="delta", missing=[])],
    ("split", "east"): [RIDGE, DELTA],
    ("quiet", "east"): [HARBOR, RIDGE, DELTA],
    ("base", "central"): [RIDGE, HARBOR, PLAIN],
    ("preferred", "central"): [RIDGE, HARBOR, PLAIN],
}


def expected(key, case, profile):
    """Attach literal routing decisions to the original independently scheduled assignment."""
    preview = prior.expected(key, case)
    status, provider, recipients = OUTCOMES[profile, case.current, case.revision]
    destination = preview["after"]["warehouse"]
    reservation = dict(provider=provider, warehouse=destination, quantity=1) if provider else None
    candidates = [] if status == "NoMove" else OFFERS[profile, destination]
    return dict(preview=preview, status=status, candidates=candidates,
                reservation=reservation, recipients=list(recipients))


def route(key, revision):
    """Address the new sibling by opaque order identity and historical decision revision."""
    return prior.route(key, revision).removesuffix("preview") + "impact"


def access(host, tokens, keys):
    """Check credential precedence and distinguish historical field and partner identity."""
    key = keys[i8.POST]
    for who, code in [(None, 401), ("bad", 401), ("partner_a", 403), ("partner_b", 403), ("ACTIVITY_Bot", 403)]:
        token = "invalid" if who == "bad" else tokens.get(who)
        for order in (key, "missing"):
            require(f"access/{who}/{order}", request(host, token, route(order, 7))[0], code)
    for order, revision in [(key, 5), (key, 9), (keys[i8.GET], 7), ("missing", 7)]:
        require(f"absent/{order}/{revision}", request(host, tokens[prior.OP], route(order, revision))[0], 404)


def compare(label, response, wanted):
    """Name the first divergent field and reject extra fields or wrong JSON types."""
    code, body = response
    require(label + "/http", code, 200)
    require(label + "/object", isinstance(body, dict), True)
    for field, value in wanted.items():
        require(label + "/" + field, body.get(field), value)
    require(label + "/exact", body, wanted)
    return body


def observe(host, tokens, keys, current, profile):
    """Exercise all applicable forecasts with and without forged authority and policy hints."""
    access(host, tokens, keys)
    key = keys[i8.POST]
    plans = {}
    for case in prior.CASES:
        if case.current != current:
            continue
        path = route(key, case.revision)
        token = tokens[case.viewer]
        label = profile + "/" + case.label
        wanted = expected(key, case, profile)
        plans[case.label] = compare(label, request(host, token, path), wanted)
        hints = "?provider=ridge&warehouse=west&operator=forged&partner=partner-a&recipient=disabled&quantity=42"
        compare(label + "/hints", request(host, token, path + hints), wanted)
    return plans
