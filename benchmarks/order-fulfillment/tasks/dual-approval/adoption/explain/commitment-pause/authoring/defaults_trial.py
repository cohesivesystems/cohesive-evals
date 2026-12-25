"""Run the #383 comparison on the partition-default SDK with a sealed discovery-only patch."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import optional_trial as trial

DATA = trial.baseline.FOLDER / "partition-defaults"
PRIOR = trial.baseline.FOLDER / "set-input"
SDK = read_json(DATA / "sdk.json")
_previous_assignment = trial.assignment


@contextmanager
def inputs():
    """Supply the verified starter overlay and keep the reference and controls unchanged."""
    with TemporaryDirectory() as scratch:
        folder = Path(scratch)
        for source in (trial.baseline.DATA / "reference-host.patch", DATA / "starter.patch", DATA / "smoke.json"):
            (folder / source.name).symlink_to(source)
        with patch.multiple(trial.baseline, DATA=folder, ORIGINAL=PRIOR, SDK=SDK):
            yield


def assignment(args):
    """Extend the matched gate with the sealed predecessor and precise discovery changes."""
    pins = _previous_assignment(args)
    names = ("defaults_trial.py", "set-input/pins.json", "set-input/results.json",
             "set-input/observations.json", "partition-defaults/sdk.json", "partition-defaults/protocol.md",
             "partition-defaults/preflight.json", "partition-defaults/starter.patch", "partition-defaults/smoke.json")
    pins["hashes"].update({name: sha(trial.baseline.FOLDER / name) for name in names})
    return pins


if __name__ == "__main__":
    with patch.multiple(trial, DATA=DATA, PRIOR=PRIOR, SDK=SDK, assignment=assignment, inputs=inputs):
        trial.main()
