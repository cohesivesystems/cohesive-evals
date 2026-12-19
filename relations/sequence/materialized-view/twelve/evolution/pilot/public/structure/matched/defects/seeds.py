"""Single-site stage 12 mutations and balanced allocation of review work."""
import random
from cohesive_evals.evidence import read_json, sha

ARMS = ("Conventional", "Cohesive")
TARGETS = dict(precedence="EV-10-1", identity="EV-11-1", move="EV-10-3", cancellation="EV-12-2")
PROBES = ("stale", "duplicate", "reverse")


def schedule():
    """Keep each trial pair adjacent while varying order and hiding labels in participant paths."""
    blocks = [(t, k) for t in (2, 3) for k in (*TARGETS, "clean")]
    random.Random(166354).shuffle(blocks)
    for i, (trial, kind) in enumerate(blocks):
        for j, arm in enumerate(ARMS if i % 2 else ARMS[::-1]):
            yield dict(name=f"case-{2*i+j+1:02}", arm=arm, trial=trial, stage=12, kind=kind)


def original(matched, slot):
    """Accept only unchanged cumulative solutions with primary passes and successful readback."""
    archive = matched / "chains/results"
    name = "gpt-{arm}-cumulative-12-{trial}".format(**slot)
    row, = [r for r in read_json(archive / "results.json")["runs"] if r["name"] == name]
    source = archive / (name + ".cs")
    if (row["source"] != sha(source) or row["kind"] != "passed" or row["passed"] != 31
            or not row["reopened"]):
        raise ValueError(name)
    return source


def replacement(kind, sdk, trial):
    """Define the affected expression in the application, leaving the SDK and scorer intact."""
    if kind == "precedence":
        if sdk:
            alias, site = ("alias", "facility") if trial == 2 else ("aliases", "facilities")
            return (f"{alias}.Row.Name ?? {site}.Row.Name", f"{site}.Row.Name ?? {alias}.Row.Name")
        if trial == 2:
            return "return alias;", "return facilityName ?? alias;"
        return "facilityName = alias;", "facilityName ??= alias;"
    if kind == "identity":
        return "new AssignedUnit(a.Id,", "new AssignedUnit(a.EquipmentId,"
    if kind == "move":
        if sdk:
            return ("view.ApplyAsync(before, after)",
                    "view.ApplyAsync(after is FacilityAlias ? null : before, after)")
        return ("scope, before as FacilityAlias, after as FacilityAlias",
                "scope, after is null ? before as FacilityAlias : null, after as FacilityAlias")
    if kind == "cancellation":
        if sdk:
            return ("view.ApplyAsync(before, after)",
                    "after is Stop { Cancelled: true } ? Task.CompletedTask : view.ApplyAsync(before, after)")
        anchor = "await using var change = await sql.BeginTransactionAsync();"
        return anchor, "if (after is Stop { Cancelled: true }) return;\n        " + anchor
    if kind in ("stale", "duplicate"):
        if sdk:
            return "a => a.FacilityId", "a => a." + ("SiteId" if kind == "stale" else "CustomerId")
        return ("a.facility_id=pair.facility_id",
                ("a.site_id" if kind == "stale" else "a.customer_id") + "=pair.facility_id")
    if kind == "reverse" and not sdk:
        return ("where s.facility_id=$1 and s.load_id>$2 and not s.cancelled",
                "where s.facility_id=$1 and s.load_id>$2")
    raise ValueError("No independent reverse predicate in this declaration")


def mutate(source, slot):
    """Return changed code and the one-based introducing line, rejecting ambiguous anchors."""
    if slot["kind"] == "clean":
        return source, None
    old, new = replacement(slot["kind"], slot["arm"] == "Cohesive", slot["trial"])
    if source.count(old) != 1:
        raise ValueError((slot, old, source.count(old)))
    return source.replace(old, new), source[:source.index(old)].count("\n")+1
