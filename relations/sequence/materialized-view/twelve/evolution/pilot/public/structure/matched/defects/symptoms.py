"""Match single and coupled failures within the same incident, plus unmodified controls."""
import random
from seeds import ARMS, replacement

SITES = {"alias": ["move"], "alias-both": ["move", "precedence"],
         "equipment": ["transfer"], "equipment-both": ["transfer", "identity"], "clean": []}


def schedule():
    """Interleave arms within trial and incident without revealing the fault count."""
    pairs = [(t, k) for t in (2, 3) for k in SITES]
    random.Random(354166).shuffle(pairs)
    for i, (trial, kind) in enumerate(pairs):
        for j, arm in enumerate(ARMS if i % 2 else ARMS[::-1]):
            yield dict(name=f"incident-{2*i+j+1:02}", arm=arm, trial=trial, stage=12, kind=kind)


def inputs():
    """Also test each masked projection defect on its own without a model session."""
    yield from schedule()
    for trial in (2, 3):
        for arm in ARMS:
            for kind in ("precedence", "identity"):
                yield dict(name=f"{kind}-{arm}-{trial}", arm=arm, trial=trial, stage=12, kind=kind)


def mutate(source, slot):
    """Apply unique one-line changes, retaining the exact locations for independent scoring."""
    sdk = slot["arm"] == "Cohesive"
    trial = slot["trial"]
    kind = slot["kind"]
    locations = {}
    for site in SITES.get(kind, [kind]):
        if site != "transfer":
            old, new = replacement(site, sdk, trial)
        elif sdk:
            old = "view.ApplyAsync(before, after)"
            new = "view.ApplyAsync(after is EquipmentAssignment ? null : before, after)"
        elif trial == 2:
            old = "Owner(before), Owner(after)"
            new = "Owner(after is EquipmentAssignment ? null : before), Owner(after)"
        else:
            old = "new object?[] { before, after }"
            new = "new object?[] { after is EquipmentAssignment ? null : before, after }"
        if source.count(old) != 1 or old.count("\n") != new.count("\n"):
            raise ValueError((slot, old))
        locations[site] = source[:source.index(old)].count("\n") + 1
        source = source.replace(old, new)
    return source, locations


def prompt(slot, template):
    """Use identical symptom text across stacks and fault counts, balancing clean reports."""
    family = slot["kind"].split("-")[0]
    if family == "clean":
        family = "alias" if slot["trial"] == 2 else "equipment"
    symptom = {
        "alias": "Dispatchers say some stops in Load Search show the wrong customer-facing facility name.",
        "equipment": "Dispatchers say the extra equipment assignments in Load Search disagree with dispatch records."
    }[family]
    return template.replace("{symptom}", symptom)


def diagnose(text, locations):
    """Score strict introducing-line sets before repair, retaining prose for causal review."""
    import json
    from design import distinct
    try:
        value = json.loads(text, object_pairs_hook=distinct)
        if not isinstance(value, dict) or set(value) != {"findings"} or not isinstance(value["findings"], list):
            raise ValueError("Invalid diagnosis")
        lines = set()
        for finding in value["findings"]:
            if (not isinstance(finding, dict) or set(finding) != {"line", "cause"}
                    or type(finding["line"]) is not int or finding["line"] < 1
                    or finding["line"] in lines or not isinstance(finding["cause"], str)
                    or not finding["cause"].strip()):
                raise ValueError("Invalid finding")
            lines.add(finding["line"])
    except ValueError:
        return dict(status="malformed")
    expected = set(locations.values())
    return dict(status="scored", exact=lines == expected, missing=sorted(expected-lines),
                extra=sorted(lines-expected), hits=sorted(lines & expected))
