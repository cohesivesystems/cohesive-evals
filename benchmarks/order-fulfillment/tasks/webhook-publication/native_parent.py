"""Build the native Alchemy remainder parent from the verified transfer-03 overlays."""

import argparse
from pathlib import Path
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "driver"))
import qualify_transfer as transfer


def prepare(root, image):
    """Rebuild the sealed source and advance its own warehouse to one committed shipment."""
    plan = transfer.read_json(transfer.CAMPAIGN / "results.json")["alchemy-native"]
    pinned = transfer.qualify_image
    with patch.object(transfer, "qualify_image", lambda work: pinned(work, image)):
        work, image = transfer.native(root)
    for stage in ("starter", "partial-release", "remainder"):
        if stage != "starter":
            transfer.apply(work, transfer.CAMPAIGN / "alchemy-native" / (stage + ".patch"))
        if transfer.digest(work) != plan[stage]["source"]:
            raise ValueError("Unexpected native parent at " + stage)
        if stage == "starter":
            transfer.check_starter(work, image, transfer.NODE, "conventional", root / "starter.dump")
        if stage == "partial-release":
            archive = root / "starter.dump"
            transfer.advance_database(work, image, transfer.NODE, "remainder", archive,
                                      transfer.sha(archive), root / "database.dump")
    work.rename(root / "work")
    transfer.record(root / "checkpoint.json", dict(source=plan["remainder"]["source"], image=image,
                                                   databaseSha256=transfer.sha(root / "database.dump")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--image")
    options = parser.parse_args()
    prepare(options.output.resolve(), options.image)
