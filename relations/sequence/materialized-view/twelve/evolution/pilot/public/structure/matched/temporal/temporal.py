"""Extend the sealed stage 18 driver with an independent dispatch timeline."""
import argparse
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import editions
import labels
import qualify17
import repair_study
from temporal_refs import adapt, starter
from visibility import replace

HERE = Path(__file__).resolve().parent
IDS = (*editions.IDS, *(f"EV-19-{i}" for i in range(1,8)))


def extend(work):
    """Apply identical source schema and complete image definitions in both projects."""
    contract = work/"Contract.cs"
    text = replace(contract.read_text(), "string? DispatchLabelId = null", "string? DispatchLabelId = null, long? DispatchAt = null")
    contract.write_text(text+"\npublic sealed record DispatchName(string Id, string LabelId, long EffectiveFrom, string Name);\n")
    schema = work/"SchemaChanges.cs"
    schema.write_text(replace(schema.read_text(), "    }\n}", '''        await sql("""
        alter table stops add column dispatch_at bigint;
        create index on stops(dispatch_label_id,dispatch_at,load_id) where not route_hidden;
        create table dispatch_names(id text collate "C" primary key,label_id text not null,
            effective_from bigint not null,name text not null,unique(label_id,effective_from));
        """);
    }
}'''))


def schema(work):
    """Install each historical extension once in the hidden project."""
    editions.schema(work)
    extend(work)


@contextmanager
def checks():
    """Reuse the original qualification schedule and restore archived helpers on exit."""
    with editions.checks():
        target = labels.HERE/"Labels.cs.txt"
        target.write_text(target.read_text()+(HERE/"Timeline.cs.txt").read_text())
        with (patch.object(labels, "extend", schema), patch.object(qualify17, "IDS", IDS),
              patch.object(repair_study, "IDS", IDS), patch.object(editions, "starter", starter),
              patch.object(editions, "adapt", adapt)):
            yield


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("references","controls"))
    for key in ("matched","locked","matrix","binary","previous","output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with checks():
        editions.qualify(args, args.action == "references")
