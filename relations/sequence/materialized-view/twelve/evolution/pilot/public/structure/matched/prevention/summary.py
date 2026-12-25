"""Check the published applications offline and calculate paired authoring outcomes."""
from collections import Counter
from pathlib import Path
from statistics import median

from cohesive_evals.evidence import read_json, sha
from evidence import scope
from study import ARMS, plan, starter

HERE = Path(__file__).resolve().parent


def verified(root=HERE, plan=plan, starter=starter, required=31):
    """Bind every change and phase counter to the published schedule and starters."""
    manifest = read_json(root/"manifest.json")
    archive = read_json(root/"results/results.json")
    if archive["manifest"] != sha(root/"manifest.json"):
        raise ValueError("Changed manifest")
    for key, digest in manifest["sealed"].items():
        if sha(root/key) != digest:
            raise ValueError(key)
    for slot, record, row in zip(plan(), manifest["records"], archive["runs"], strict=True):
        source = starter(root.parent, slot)
        name = slot["name"]
        if (any(record[k] != v or row[k] != v for k,v in slot.items())
                or record["starter"] != sha(source) or record["files"]["work/Search.cs"] != sha(source)
                or row["seal"]["source"] != row["draft"]["source"]
                or row["charged"] != row["writing"]["charged"] + row["review"]["charged"]
                or row["stop"] != "completed" or row["charged"] > manifest["tokens"]
                or row["seconds"] > manifest["seconds"]):
            raise ValueError(name)
        for key in ("draft", "final"):
            checkpoint = row[key]
            file = root/"results"/f"{name}-{key}.cs"
            if (checkpoint["source"] != sha(file) or checkpoint["scope"] != scope(source, file)
                    or checkpoint["kind"] == "passed" and (checkpoint["passed"] != required
                    or checkpoint["failed"] or not checkpoint["reopened"])):
                raise ValueError((name,key))
        yield row


def describe(group):
    """Separate outcomes from authoring, verification and structural effort."""
    phases = {}
    for key in ("writing","review"):
        phases[key] = {k:sum(r[key][k] for r in group) for k in ("charged","commands","runCommands")}
    scopes = [r["final"]["scope"] for r in group]
    members = [sum(len(r["change"][k]) for k in ("added","edited","dropped")) for r in group]
    return dict(**phases, total=sum(r["charged"] for r in group),
                seconds=round(sum(r["seconds"] for r in group),1),
                unchanged=sum(r["draft"]["source"] == r["final"]["source"] for r in group),
                draft=Counter(r["draft"]["kind"] for r in group),
                final=Counter(r["final"]["kind"] for r in group),
                churn=sum(s["added"] + s["removed"] for s in scopes),
                regions=[s["regions"] for s in scopes], members=members,
                medianMembers=median(members))


if __name__ == "__main__":
    rows = list(verified())
    for arm in ARMS:
        print(arm, describe([r for r in rows if r["arm"] == arm]))
    for a,b in zip(rows[::2],rows[1::2],strict=True):
        c,s = (a,b) if a["arm"] == ARMS[0] else (b,a)
        print(c["trial"],c["repeat"],c["charged"],s["charged"],s["charged"]-c["charged"])
