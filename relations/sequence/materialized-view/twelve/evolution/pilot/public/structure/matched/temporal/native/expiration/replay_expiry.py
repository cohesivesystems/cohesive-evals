"""Replay only unsupported sources, preserving the original grades and fixtures."""
import argparse
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

import expiry
import replay_time
from expiry_study import validate

SCALAR = r'''        if (text.Contains("equipment_assignments ") &&
            values is [string[] equipment21, string, int bound21, string[] markets21, long[] starts21, long] &&
            equipment21.Length == 1 && markets21.Length == 1 && starts21.Length == 1 &&
            Regex.IsMatch(text, @"unnest\s*\(\s*\$1::text\[\]\s*,\s*\$4::text\[\]\s*,\s*\$5::bigint\[\]\s*\)") &&
            Regex.IsMatch(text, @"\bassigned_at\s*<\s*\$6\b") && OrderedPage(text, 2, 3))
        {
            ReverseLimits.Add(bound21);
            return;
        }
        if (text.Contains("equipment_assignments ") &&
            values is [string[] equipmentFlag, string, int boundFlag, string[] marketsFlag, long[] startsFlag, bool, long] &&
            equipmentFlag.Length is 1 or 2 && marketsFlag.Length == equipmentFlag.Length && startsFlag.Length == equipmentFlag.Length &&
            Regex.IsMatch(text, @"unnest\s*\(\s*\$1::text\[\]\s*,\s*\$4::text\[\]\s*,\s*\$5::bigint\[\]\s*\)") &&
            Regex.IsMatch(text, @"\bnot \$6 or a\.assigned_at\s*<\s*\$7\b") && OrderedPage(text, 2, 3))
        {
            ReverseLimits.Add(boundFlag);
            return;
        }
'''


def instrument(work, *args):
    """Recognize a single upper cutoff with one partition and checked keyset paging."""
    expiry.instrument(work, *args)
    path = work / "Probe.cs"
    anchor = '        if (text.Contains("equipment_assignments ") && values is [string[], string, int, ..])'
    path.write_text(expiry.replace(path.read_text(), anchor, SCALAR + anchor))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    baseline = SimpleNamespace(instrument=replay_time.instrument)
    with (expiry.checks(), patch.object(expiry.equipment, "replay_time", baseline),
          patch.object(replay_time, "HERE", expiry.HERE),
          patch.object(replay_time, "validate", validate), patch.object(replay_time, "instrument", instrument)):
        args = parser.parse_args()
        replay_time.replay(args)
        receipt = args.output / "diagnostic/replay.json"
        data = replay_time.read_json(receipt)
        data["extension"] = replay_time.sha(Path(__file__))
        replay_time.dump(receipt, data)
