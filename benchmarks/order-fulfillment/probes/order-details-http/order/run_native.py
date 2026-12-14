"""Run the order projection comparison in disposable native PostgreSQL containers."""

import argparse
import os
import sys
from pathlib import Path
from tempfile import mkdtemp

from cohesive_evals.postgres import IMAGE
from cohesive_evals.runtime import run

PROBE = Path(__file__).resolve().parents[1]


def benchmark(sdk, work, study="order"):
    """Build the chosen comparison in fresh work space and stop on any native failure."""
    run("docker", "image", "inspect", IMAGE, "--format", "{{.Id}}")
    env = dict(os.environ, PYTHONPATH=str(PROBE.parents[3]))
    python = (sys.executable, "-B")
    run(
        *python,
        PROBE / "prepare.py",
        work,
        f"--{study}",
        "--sdk",
        sdk,
        env=env,
        timeout=600,
    )
    for script, args in (
        ("guard.py", ()),
        ("limits.py", ("conditions", "boundaries")),
        ("compare_hot.py", ("results",)),
        ("compare_hot.py", ("results", "--verify")),
    ):
        run(
            *python, script, *args, "--engine", "native", cwd=work, env=env, timeout=900
        )
    print(work / "results/summary.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", type=Path, required=True)
    study = parser.add_mutually_exclusive_group()
    study.add_argument(
        "--rebind",
        dest="study",
        action="store_const",
        const="rebind",
        help="Compare fresh and reused commands on the same leased read",
    )
    study.add_argument(
        "--queued",
        dest="study",
        action="store_const",
        const="queued",
        help="Compare a parallel session with bounded database concurrency",
    )
    study.add_argument(
        "--parallel",
        dest="study",
        action="store_const",
        const="parallel",
        help="Compare ordinary pooling with a bounded group of leased connections",
    )
    study.add_argument(
        "--async-state",
        dest="study",
        action="store_const",
        const="async-state",
        help="Compare the previous SDK and recycled projection async state",
    )
    study.add_argument(
        "--allocation",
        dest="study",
        action="store_const",
        const="allocation",
        help="Compare owned JSON buffers and bounded scratch reuse on identical SQL",
    )
    study.add_argument(
        "--session",
        dest="study",
        action="store_const",
        const="session",
        help="Compare connection lifetime on the same SDK with a leased C# control",
    )
    study.add_argument(
        "--execution",
        dest="study",
        action="store_const",
        const="execution",
        help="Compare pooled readers with nested and inlined statements",
    )
    study.add_argument(
        "--binding",
        dest="study",
        action="store_const",
        const="binding",
        help="Compare dictionary and direct scalar binding with the same decoder",
    )
    study.add_argument(
        "--buffered",
        dest="study",
        action="store_const",
        const="buffered",
        help="Compare the original and single-pass buffered child decoders",
    )
    study.add_argument(
        "--equality",
        dest="study",
        action="store_const",
        const="equality",
        help="Compare forced C and column equality against identical default partitions",
    )
    study.add_argument(
        "--partition",
        dest="study",
        action="store_const",
        const="partition",
        help="Repeat the earlier schema collation study",
    )
    parser.set_defaults(study="order")
    parser.add_argument(
        "--work", type=Path, help="Fresh directory outside the evaluation checkout"
    )
    args = parser.parse_args()
    work = args.work or Path(mkdtemp(prefix="order-native-")) / "trial"
    benchmark(args.sdk.resolve(), work.resolve(), args.study)
