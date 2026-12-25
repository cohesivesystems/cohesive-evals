"""Run the offline decision and compensation probe against a copy of the qualified P4 application."""

import argparse
from pathlib import Path
from unittest.mock import patch

from verify_fallback import HERE, p1
from challenge import checked, inspect_effects


def inspect(folder, output):
    """Require the live-graded application digest and fail if either winner's checks are absent."""
    work, report = checked(folder, "cohesive")
    with patch.object(inspect_effects, "HERE", HERE):
        inspect_effects.inspect(work, report)
    names = ["Inspect.cs", "inspect_fallback.py", "../preferences/challenge.py",
             "../compensation/inspect_effects.py", "cohesive-results.json"]
    p1.dump(output, dict(application=report["application"], providers=[p1.NORTH, p1.SOUTH],
                         inputs={name: p1.sha(HERE / name) for name in names}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    options = parser.parse_args()
    inspect(options.folder.resolve(), options.output.resolve())
