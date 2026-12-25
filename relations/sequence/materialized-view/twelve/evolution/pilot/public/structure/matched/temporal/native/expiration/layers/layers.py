"""Add independent equipment and market histories to the frozen expiration task."""
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import expiry
from expiry import editions, labels, qualify17, repair_study, replace
import replay_native

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "native"
IDS = (*expiry.IDS, *(f"EV-22-{n}" for n in range(1, 8)))


def starter(matched, slot):
    """Accept only first-repeat finals with full direct or diagnostic readback."""
    name = f"{slot['arm']}-{slot['trial']}-1"
    path = BASE / "results" / (name + "-final.cs")
    row, = [r for r in read_json(BASE / "results/results.json")["runs"] if r["name"] == name]
    grade = row["final"]
    if sha(path) != grade["source"]:
        raise ValueError(name)
    if grade["kind"] == "unsupported":
        grade, = [r["outcome"] for r in read_json(BASE / "replay.json")["rows"]
                  if name + "-final" in r["checkpoints"] and r["source"] == sha(path)]
    if not (
            grade["kind"] == "passed" and grade["passed"] == 77 and grade["reopened"]):
        raise ValueError(name)
    return path


def extend(work):
    """Give both applications and the scorer identical schema and event records."""
    contract = work / "Contract.cs"
    schema = work / "SchemaChanges.cs"
    for kind, key, column in (("Unit", "EquipmentId", "equipment_id"), ("Market", "Market", "market")):
        table = kind.lower() + "_names"
        contract.write_text(contract.read_text() + f"""
public sealed record {kind}Name(string Id, string {key}, long EffectiveFrom, string Name, long? ExpiresAt = null);
""")
        ddl = f'''        await sql("""
        create table {table}(id text primary key,{column} text not null,effective_from bigint not null,
            name text not null,expires_at bigint check (expires_at > effective_from),unique({column},effective_from));
        create index on equipment_assignments({column},assigned_at,load_id);
        """);
'''
        schema.write_text(replace(schema.read_text(), "    }\n}", ddl + "    }\n}"))


def schema(work):
    """Build all earlier stages before installing the two new tables."""
    expiry.schema(work)
    extend(work)


def instrument(work, *args):
    """Freeze stage 21 diagnostic coverage and check single-partition reverse image arrays."""
    replay_native.instrument(work, *args)
    path = work / "Probe.cs"
    anchor = '        if (text.Contains("equipment_assignments ") && values is [string[], string, int, ..])'
    path.write_text(replace(path.read_text(), anchor, r'''        if (text.Contains("equipment_assignments ") &&
            values is [string[] ids22, string, int limit22, long[] starts22, ..] &&
            ids22.Length is 1 or 2 && ids22.Length == starts22.Length &&
            Regex.IsMatch(text, @"unnest\s*\(\s*\$1::text\[\]\s*,\s*\$4::bigint\[\]") &&
            OrderedPage(text, 2, 3))
        {
            if (values.Length == 4 || values is [_,_,_,_,long] or [_,_,_,_,bool,long] ||
                (values is [_,_,_,_,Array ends22, ..] && (ends22 is long[] || ends22 is long?[]) &&
                 ends22.Length == ids22.Length && (values.Length == 5 ||
                 (values is [_,_,_,_,_,bool[] flags22] && flags22.Length == ids22.Length))))
                ReverseLimits.Add(limit22);
            else Unknown.Add(text);
            return;
        }
''' + anchor))
    reopen = work / "Reopen.cs"
    anchor = "alter table equipment_names set schema hidden;"
    reopen.write_text(replace(reopen.read_text(), anchor, anchor + """
            alter table unit_names set schema hidden;
            alter table market_names set schema hidden;"""))


@contextmanager
def checks():
    """Keep the entire inherited prefix and isolate new scorer edits in temporary files."""
    with expiry.checks():
        path = labels.HERE / "Labels.cs.txt"
        path.write_text(path.read_text() + (HERE / "Layers.cs.txt").read_text())
        previous = qualify17.visibility.fixture

        def fixture(work):
            """Reject fallback table reads by Route Search."""
            previous(work)
            program = work / "Program.cs"
            program.write_text(replace(program.read_text(), 'string[] unrelated = ["equipment_names",',
                                       'string[] unrelated = ["unit_names", "market_names", "equipment_names",'))

        with (patch.object(labels, "extend", schema), patch.object(qualify17, "IDS", IDS),
              patch.object(repair_study, "IDS", IDS), patch.object(editions, "starter", starter),
              patch.object(editions, "adapt", lambda source, arm: (HERE / (arm + ".cs")).read_text()),
              patch.object(qualify17, "project", instrument), patch.object(qualify17.visibility, "fixture", fixture)):
            yield
