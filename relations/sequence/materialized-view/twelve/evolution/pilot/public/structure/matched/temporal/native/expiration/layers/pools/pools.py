"""Extend the stage 22 fixture with an independent equipment pool history and per-load summaries."""
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import layers
from layers import editions, labels, qualify17, repair_study, replace

HERE = Path(__file__).resolve().parent
BASE = layers.HERE
IDS = (*layers.IDS, *(f"EV-23-{n}" for n in range(1, 7)))


def starter(matched, slot):
    """Require a first-repeat parent with all stage 22 checks and reopened documents."""
    name = f"{slot['arm']}-{slot['trial']}-1"
    path = BASE / "results" / (name + "-final.cs")
    row, = [r for r in read_json(BASE / "results/results.json")["runs"] if r["name"] == name]
    grade = row["final"]
    if (sha(path) != grade["source"] or grade["kind"] != "passed"
            or grade["passed"] != len(layers.IDS) or not grade["reopened"]):
        raise ValueError(name)
    return path


def extend(work):
    """Apply only the public stage 23 contract and PostgreSQL DDL."""
    contract = work / "Contract.cs"
    text = replace(contract.read_text(), "record Document(", "partial record Document(")
    text = replace(text, "string AssignmentId, string EquipmentId, string? TypeName);",
                   "string AssignmentId, string EquipmentId, string? TypeName, string? Pool = null);")
    contract.write_text(text + """
public sealed record EquipmentPool(string Id, string EquipmentId, long EffectiveFrom, string Name, long? ExpiresAt = null);
public sealed record PoolSummary(string? Pool, int Assignments, int Units, int NamedTypes, int Unnamed);
""")
    schema = work / "SchemaChanges.cs"
    ddl = '''        await sql("""
        create table equipment_pools(id text primary key,equipment_id text not null,effective_from bigint not null,
            name text not null,expires_at bigint check (expires_at > effective_from),unique(equipment_id,effective_from));
        """);
'''
    schema.write_text(replace(schema.read_text(), "    }\n}", ddl + "    }\n}"))


def schema(work):
    """Install the full schema in a disposable scorer workspace."""
    layers.schema(work)
    extend(work)


def instrument(work, *args):
    """Hide the new source at reopen along with the earlier histories."""
    layers.instrument(work, *args)
    path = work / "Reopen.cs"
    anchor = "alter table unit_names set schema hidden;"
    path.write_text(replace(path.read_text(), anchor, anchor + "\n            alter table equipment_pools set schema hidden;"))


@contextmanager
def checks():
    """Keep the original checks in order and install stage 23 only in the temporary project."""
    with layers.checks():
        path = labels.HERE / "Labels.cs.txt"
        path.write_text(path.read_text() + (HERE / "Pools.cs.txt").read_text())
        previous = qualify17.visibility.fixture

        def fixture(work):
            """Verify summaries from explicit fixture rows on every stage 23 read and publication."""
            previous(work)
            program = work / "Program.cs"
            text = replace(program.read_text(), 'string[] unrelated = ["unit_names",',
                           'string[] unrelated = ["equipment_pools", "unit_names",')
            text = replace(text, "async Task Verify(string? name = null)",
                           (HERE / "Summary.cs.txt").read_text() + "\nasync Task Verify(string? name = null)")
            text = replace(text, '        Equal(doc, await view.GetAsync(id), $"document {id}");',
                           '''        var actual23 = await view.GetAsync(id);
        Equal(doc, actual23, $"document {id}");
        if (verifyPools) await VerifySummary(name, id, doc, actual23!);''')
            program.write_text(text)

        with (patch.object(labels, "extend", schema), patch.object(qualify17, "IDS", IDS),
              patch.object(repair_study, "IDS", IDS), patch.object(editions, "starter", starter),
              patch.object(editions, "adapt", lambda source, arm: (HERE / (arm + ".cs")).read_text()),
              patch.object(qualify17, "project", instrument), patch.object(qualify17.visibility, "fixture", fixture)):
            yield
