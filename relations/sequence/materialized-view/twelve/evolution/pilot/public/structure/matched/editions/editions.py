"""Qualify issued-edition behavior on the frozen stage 17 driver and corrected feed."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import capacity_study
import labels
import label_study
import qualify17
import repair_study
from references import adapt, starter
from study import seal
from visibility import replace

HERE = Path(__file__).resolve().parent
IDS = (*capacity_study.IDS, *(f"EV-18-{i}" for i in range(1,8)))
BASE_EXTEND = labels.extend


def extend(work):
    """Give authors and the driver identical nullable load fields and archive DDL."""
    contract = work/"Contract.cs"
    text = replace(contract.read_text(), "string? EquipmentId);", "string? EquipmentId, string? ManifestEdition = null);")
    contract.write_text(text+"\npublic sealed record LabelEdition(string Id, string Edition, string LabelId, string Name);\n")
    schema = work/"SchemaChanges.cs"
    schema.write_text(replace(schema.read_text(), "    }\n}", '''        await sql("""
        alter table loads add column manifest_edition text;
        create index on loads(manifest_edition,id);
        create table label_editions(id text collate "C" primary key, edition text not null,
            label_id text not null, name text not null, unique(edition,label_id));
        """);
    }
}'''))


def schema(work):
    """Extend the stage 16 driver project once before inserting the extra checks."""
    BASE_EXTEND(work)
    extend(work)


@contextmanager
def checks():
    """Keep archived modules unchanged and append the new oracle after every inherited check."""
    with TemporaryDirectory() as folder:
        path = Path(folder)
        parts = (labels.HERE/"Labels.cs.txt", capacity_study.HERE/"Capacity.cs.txt", HERE/"Editions.cs.txt")
        (path/"Labels.cs.txt").write_text("".join(p.read_text() for p in parts))
        with (patch.object(labels, "HERE", path), patch.object(labels, "extend", schema),
              patch.object(qualify17, "IDS", IDS), patch.object(repair_study, "IDS", IDS)):
            yield


def qualify(args, references):
    """Grade the two positive references or all eight unchanged applications."""
    root = args.output/"controls"
    root.mkdir(parents=True, exist_ok=True)

    def one(slot):
        """Seal source identity before running an isolated database fixture."""
        path = starter(args.matched, slot)
        if references:
            slot = dict(slot, name="reference-"+slot["arm"])
            text = adapt(path.read_text(), slot["arm"])
            path = root/(slot["name"]+".cs")
            path.write_text(text)
        seal(path, root/slot["name"], slot["name"])
        qualify17.evaluate(args, root, slot)

    slots = [s for s in label_study.schedule() if s["repeat"] == 1 and (not references or s["trial"] == 1)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(one, slots))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("references", "controls"))
    for key in ("matched","locked","matrix","binary","previous","output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with checks():
        qualify(args, args.action == "references")
