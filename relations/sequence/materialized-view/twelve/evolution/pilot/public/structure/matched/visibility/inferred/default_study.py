"""Run the frozen stage 15 workflow with inferred limits and optional empty inputs."""
import argparse
import asyncio
from pathlib import Path

from cohesive_evals.evidence import read_json, sha
from defaults import default_study as workflow

HERE = Path(__file__).resolve().parent
REVISION = "35252c219b61497ac76c11e7c9835477e12bd47b"
prior = workflow.prior

# Reuse the sealed default-sharing controller in this process. Only the study
# directory and Relations revision vary. Keep the historical files untouched.
workflow.HERE = HERE
workflow.REVISION = REVISION


def validate(args):
    """Check the archived controller and the current packet and control identities."""
    previous = HERE.parent/"defaults"
    if sha(previous/"default_study.py") != read_json(previous/"manifest.json")["sealed"]["default_study.py"]:
        raise ValueError("Changed visibility controller")
    workflow.validate(args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "validate", "live", "grade", "export"))
    for key in ("matched", "original", "previous", "locked", "matrix", "binary", "controls", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    if args.action == "prepare":
        workflow.prepare(args)
    else:
        validate(args)
        if args.action == "live":
            asyncio.run(prior.run(args))
        elif args.action == "grade":
            slots = list(prior.schedule())
            for index in range(0, len(slots), 2):
                prior.grade_pair(args, slots[index:index+2])
        elif args.action == "export":
            import evidence
            args.archive = args.output/"results"
            evidence.export(args, prior.schedule, prior.base, prior.verdict, validate)
