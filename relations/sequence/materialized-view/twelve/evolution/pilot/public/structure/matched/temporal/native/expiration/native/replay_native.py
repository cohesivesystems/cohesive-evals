"""Repeat the previous diagnostic observer on frozen unsupported checkpoints only."""
import argparse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from expiry import checks, equipment, replace
from native_expiry import HERE, validate
import replay_expiry
import replay_time


def instrument(work, *args):
    """Recognize explicit flag casts and aligned open-end vectors in diagnostic copies only."""
    replay_expiry.instrument(work, *args)
    path = work / "Probe.cs"
    text = replace(path.read_text(), r"\bnot \$6 or a\.assigned_at\s*<\s*\$7\b",
        r"(?:\bnot )?\$6(?:::boolean)? or a\.assigned_at\s*<\s*\$7(?:::bigint)?\b")
    anchor = '        if (text.Contains("equipment_assignments ") && values is [string[], string, int, ..])'
    path.write_text(replace(text, anchor, r'''        if (text.Contains("equipment_assignments ") &&
            values is [string[] units21Vector, string, int pageLimit, string[] zones, long[] starts21Vector, long[] ends, bool[] openEnds] &&
            units21Vector.Length is 1 or 2 && zones.Length == units21Vector.Length && starts21Vector.Length == units21Vector.Length &&
            ends.Length == units21Vector.Length && openEnds.Length == units21Vector.Length &&
            Regex.IsMatch(text, @"unnest\s*\(\s*\$1::text\[\]\s*,\s*\$4::text\[\]\s*,\s*\$5::bigint\[\]\s*,\s*\$6::bigint\[\]\s*,\s*\$7::boolean\[\]\s*\)") &&
            OrderedPage(text, 2, 3))
        {
            ReverseLimits.Add(pageLimit);
            return;
        }
''' + anchor))


def replay(args):
    """Keep this additional SQL coverage separate from official outcomes."""
    baseline = SimpleNamespace(instrument=replay_time.instrument)
    with (checks(), patch.object(equipment, "replay_time", baseline),
          patch.object(replay_time, "HERE", HERE), patch.object(replay_time, "validate", validate),
          patch.object(replay_time, "instrument", instrument)):
        replay_time.replay(args)
        receipt = args.output / "diagnostic/replay.json"
        data = replay_time.read_json(receipt)
        data["extension"] = replay_time.sha(Path(__file__))
        replay_time.dump(receipt, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    replay(parser.parse_args())
