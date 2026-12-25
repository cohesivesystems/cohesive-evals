"""Qualify market-specific assignment history against the extended stage 19 driver."""
import argparse
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import editions
import labels
import qualify17
import repair_study
import replay_time
import temporal
from visibility import replace

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "authoring"
IDS = (*temporal.IDS, *(f"EV-20-{i}" for i in range(1, 7)))


def starter(matched, slot):
    """Require a passing stage 19 final, including independently replayed conventional grades."""
    root = matched / "temporal/native/authoring"
    name = f"{slot['arm']}-{slot['trial']}-1"
    row, = [r for r in read_json(root / "results/results.json")["runs"] if r["name"] == name]
    source = root / "results" / (name + "-final.cs")
    grade = row["final"]
    if grade["source"] != sha(source):
        raise ValueError(name)
    if grade["kind"] == "unsupported":
        group, = [g for g in read_json(root / "replay.json")["rows"] if name + "-final" in g["checkpoints"]]
        if group["source"] != sha(source):
            raise ValueError(name)
        grade = group["outcome"]
    if grade["kind"] != "passed" or grade["passed"] != 65 or not grade["reopened"]:
        raise ValueError(name)
    return source


def extend(work):
    """Apply identical nullable fields and indexed history to author and hidden workspaces."""
    contract = work / "Contract.cs"
    text = replace(contract.read_text(), "EquipmentAssignment(string Id, string LoadId, string EquipmentId);",
                   "EquipmentAssignment(string Id, string LoadId, string EquipmentId, string? Market = null, long? AssignedAt = null);")
    contract.write_text(text + "\npublic sealed record EquipmentName(string Id, string EquipmentId, string Market, long EffectiveFrom, string Name);\n")
    schema = work / "SchemaChanges.cs"
    schema.write_text(replace(schema.read_text(), "    }\n}", '''        await sql("""
        alter table equipment_assignments add column market text, add column assigned_at bigint;
        create index on equipment_assignments(equipment_id,market,assigned_at,load_id);
        create table equipment_names(id text primary key,equipment_id text not null,market text not null,
            effective_from bigint not null,name text not null,unique(equipment_id,market,effective_from));
        """);
    }
}'''))


def schema(work):
    """Install all previous schema extensions before the assignment fields."""
    temporal.schema(work)
    extend(work)


def instrument(work, *args):
    """Recognize ordered reverse queries with zipped composite images before forward reads."""
    replay_time.instrument(work, *args)
    path = work / "Probe.cs"
    anchor = '        if (text.Contains("from equipment_assignments ") && values.FirstOrDefault() is string[] owners)'
    path.write_text(replace(path.read_text(), anchor, r'''        if (text.Contains("equipment_assignments ") && values is [string[], string, int, ..])
        {
            if (values is [string[] units, string, int bound, string[] markets, long[] starts] &&
                units.Length is 1 or 2 && units.Length == markets.Length && units.Length == starts.Length &&
                Regex.IsMatch(text, @"\bunnest\s*\(\s*\$1::text\[\]\s*,\s*\$4::text\[\]\s*,\s*\$5::bigint\[\]\s*\)") &&
                OrderedPage(text, 2, 3))
                ReverseLimits.Add(bound);
            else
                Unknown.Add(text);
            return;
        }
''' + anchor))
    reopen = work / "Reopen.cs"
    anchor = "alter table equipment set schema hidden;"
    reopen.write_text(replace(reopen.read_text(), anchor, anchor + """
            alter table equipment_names set schema hidden;
            alter table equipment_assignments set schema hidden;
            alter table dispatch_names set schema hidden;"""))


def reference(source, arm):
    """Return the complete reviewed application for the first starter in each arm."""
    return (HERE / (arm + ".cs")).read_text()


@contextmanager
def checks():
    """Append independent expectations, keeping all historic scorer files unchanged."""
    with temporal.checks():
        path = labels.HERE / "Labels.cs.txt"
        path.write_text(path.read_text() + (HERE / "Equipment.cs.txt").read_text())
        original = qualify17.visibility.fixture

        def fixture(work):
            """Reject history reads from Route Search in addition to the inherited exclusions."""
            original(work)
            program = work / "Program.cs"
            program.write_text(replace(program.read_text(), 'string[] unrelated = ["carriers",',
                                       'string[] unrelated = ["equipment_names", "carriers",'))

        with (patch.object(labels, "extend", schema), patch.object(qualify17, "IDS", IDS),
              patch.object(repair_study, "IDS", IDS), patch.object(editions, "starter", starter),
              patch.object(editions, "adapt", reference), patch.object(qualify17, "project", instrument),
              patch.object(qualify17.visibility, "fixture", fixture)):
            yield


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("references", "controls"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with checks():
        editions.qualify(args, args.action == "references")
