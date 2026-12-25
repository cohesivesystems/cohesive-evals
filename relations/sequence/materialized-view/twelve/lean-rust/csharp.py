"""Rebuild and qualify the two C# arms from the current 100K comparison."""
import argparse
from pathlib import Path
import sys

from cohesive_evals.evidence import sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from current_scale import REVISION, pilot, prepare


def qualify(repository, output):
    """Use the overlapping-read conventional control and pinned concurrent Cohesive SDK."""
    with verification_run(output, "cschecks", pilot.VerdictError) as session, pilot.mongo(session) as (port, image):
        cases = prepare(session, port, output, repository, True)
        sources = {name: sha(output / name.lower() / "references" / (name + ".cs"))
                   for name in ("Conventional", "Cohesive")}
        session.report(dict(revision=REVISION, dotnet=capture("dotnet", "--version"), overlap=True,
                            mongoImageId=image, cases=cases, sources=sources))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    qualify(args.repository.resolve(), args.output.resolve())
