"""Run the matched warehouse trial with the SDK supporting input-dependent Set assignments."""
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import optional_trial as trial

DATA = trial.baseline.FOLDER / "set-input"
PRIOR = trial.DATA
SDK = read_json(DATA / "sdk.json")
_previous_assignment = trial.assignment


def assignment(args):
    """Extend the previous dispatch gate with the exact comparator and experiment files."""
    pins = _previous_assignment(args)
    names = ("set_trial.py", "optional-reads/pins.json", "optional-reads/results.json",
             "optional-reads/observations.json", "set-input/sdk.json", "set-input/protocol.md",
             "set-input/smoke.json")
    pins["hashes"].update({name: sha(trial.baseline.FOLDER / name) for name in names})
    return pins


def configuration():
    """Scope the SDK and evidence paths to this run, leaving historical trials intact."""
    return patch.multiple(trial, DATA=DATA, PRIOR=PRIOR, SDK=SDK, assignment=assignment)


if __name__ == "__main__":
    with configuration():
        trial.main()
