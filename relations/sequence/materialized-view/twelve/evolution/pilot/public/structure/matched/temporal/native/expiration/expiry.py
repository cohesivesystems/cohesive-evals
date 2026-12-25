"""Run all 71 prior checks before testing explicit ends and gaps."""
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
import equipment
from equipment import editions, qualify17, labels, repair_study, replace
from review21 import starter, OLD as PRIOR

HERE = Path(__file__).resolve().parent
IDS = (*equipment.IDS, *(f"EV-21-{i}" for i in range(1,7)))


def extend(work):
    """Install the same nullable exclusive endpoint in both projects."""
    contract = work / "Contract.cs"
    contract.write_text(replace(contract.read_text(), "string Market, long EffectiveFrom, string Name);",
                                "string Market, long EffectiveFrom, string Name, long? ExpiresAt = null);"))
    schema = work / "SchemaChanges.cs"
    schema.write_text(replace(schema.read_text(), "    }\n}", '''        await sql("alter table equipment_names add column expires_at bigint check (expires_at > effective_from)");
    }
}'''))


def schema(work):
    """Install the cumulative schema in order."""
    equipment.schema(work)
    extend(work)


def instrument(work, *args):
    """Allow the previous zipped triple plus an aligned nullable endpoint array."""
    equipment.instrument(work, *args)
    probe = work / "Probe.cs"
    anchor = '        if (text.Contains("equipment_assignments ") && values is [string[], string, int, ..])'
    probe.write_text(replace(probe.read_text(), anchor, r'''        if (text.Contains("equipment_assignments ") &&
            values is [string[] ids21, string, int page21, string[] zones21, long[] times21, Array ends21])
        {
            if (ids21.Length is 1 or 2 && ids21.Length == zones21.Length && ids21.Length == times21.Length &&
                ids21.Length == ends21.Length && (ends21 is long[] || ends21 is long?[]) &&
                Regex.IsMatch(text, @"unnest\s*\(\s*\$1::text\[\]\s*,\s*\$4::text\[\]\s*,\s*\$5::bigint\[\]\s*,\s*\$6::bigint\[\]\s*\)") &&
                OrderedPage(text, 2, 3)) ReverseLimits.Add(page21);
            else Unknown.Add(text);
            return;
        }
''' + anchor))


@contextmanager
def checks():
    """Extend temporary scorer files without changing stage 20 archives."""
    with equipment.checks():
        path = labels.HERE / "Labels.cs.txt"
        path.write_text(path.read_text() + (HERE / "Expiry.cs.txt").read_text())
        with (patch.object(labels, "extend", schema), patch.object(qualify17, "IDS", IDS),
              patch.object(repair_study, "IDS", IDS), patch.object(editions, "starter", starter),
              patch.object(editions, "adapt", lambda source, arm: (HERE / (arm + ".cs")).read_text()),
              patch.object(qualify17, "project", instrument)):
            yield
