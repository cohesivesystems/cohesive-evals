"""Run the archived temporal observer extension only for unsupported native-study checkpoints."""
import argparse
from pathlib import Path
from unittest.mock import patch

import replay_time
from native_study import HERE, checks, validate


def replay(args):
    """Bind the baseline replay to the new schedule and preserve the original observer and grades."""
    with (checks(), patch.object(replay_time, "HERE", HERE),
          patch.object(replay_time, "validate", validate)):
        replay_time.replay(args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    replay(parser.parse_args())
