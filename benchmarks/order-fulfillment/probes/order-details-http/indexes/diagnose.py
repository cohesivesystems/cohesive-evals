"""Test root equality and LIMIT independently on the indexed fixture, outside HTTP timings."""

from pathlib import Path
from tempfile import TemporaryDirectory

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.fixture import application, control, request


def diagnose(root):
    """Require matching seed, live query and cardinalities before retaining generic plans."""
    trial = read_json(root / "results/prepared.json")
    seed = root / "seed.json"
    if trial["seed"] != sha(seed):
        raise ValueError("Seed changed")
    with (
        TemporaryDirectory(dir=root) as scratch,
        application(
            root / "conditions/direct", Path(scratch) / "host", seed, "pglite", False
        ) as (client, pg, version),
    ):
        host = trial["hosts"]["direct"]
        if control(pg, "expand") != host["layout"] or version != host["version"]:
            raise ValueError("Different layout")
        control(pg, "trace")
        status, _ = request(client, "small")
        if status != 200 or control(pg, "stop") != host["trace"]:
            raise ValueError("Different live query")
        plans = control(pg, "alternatives")
        if len(plans) != 4 or any(
            plan["Plan"]["Actual Rows"] != 512 for plan in plans.values()
        ):
            raise ValueError("Unexpected diagnostic cardinality")
        dump(root / "results/alternatives.json", plans)


if __name__ == "__main__":
    diagnose(Path.cwd())
