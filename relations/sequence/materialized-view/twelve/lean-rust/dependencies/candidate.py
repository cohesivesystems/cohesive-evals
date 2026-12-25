"""Qualify the dependency change with the frozen twelve-input build and scorer."""
import argparse
from pathlib import Path
import sys
from unittest.mock import patch

from cohesive_evals.evidence import read_json

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
import build
import run
import release
import gate

SDK = "129ed8c8749040193e5e696cd4ccef40b40be186"


def prepare(repo, output):
    """Build both profiles and require the same model and scorer observations as the control."""
    sdk = output / "sdk"
    debug = output / "debug"
    # Keep the original recipes and evidence immutable. Both the archive
    # builder and its independent binary check must use the candidate pin.
    with patch.object(build, "SDK", SDK), patch.object(run, "SDK", SDK):
        if not (sdk / "build.json").exists():
            build.prepare(repo, sdk)
        run.qualify(sdk, debug)
        baseline = read_json(BASE / "report.json")
        candidate = read_json(debug / "report.json")
        for field in ("inputs", "cases", "staged", "pages", "supplement"):
            if candidate["conditions"][field] != baseline["conditions"][field]:
                raise ValueError(f"Changed qualification evidence for {field}")
        release.prepare(sdk, output / "release")
        # The release scorer requires an archive-identical debug qualification.
        with patch.object(gate, "HERE", debug):
            gate.qualify(sdk, output / "release", output / "checked")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.repo.resolve(), args.output.resolve())
