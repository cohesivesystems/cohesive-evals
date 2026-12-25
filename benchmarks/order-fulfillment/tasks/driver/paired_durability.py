"""Replay fixed implementations on the matched durability gates without spending an author turn."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

import matched_durability as matched
import native_history
import concurrency_audit
from author_database import IMAGE
from cohesive_evals.evidence import read_json, sha

HERE = Path(__file__).resolve().parent
EXPERIMENT = matched.ROOT.parents[1] / "experiments/fulfillment-durability-lean-v1.json"
SPEC = read_json(EXPERIMENT)
CONTROL = SPEC["arms"]["conventional"]
ARCHIVE = matched.DURABLE / CONTROL["archive"]
FROZEN = CONTROL["inputs"]
REPORTS = ("grade.json", "native.json", "concurrency.json")


def oracle():
    """Bind the shared schedule, transport, quota, conservation and history checks."""
    paths = [HERE / name for name in ("matched_durability.py", "concurrency_audit.py", "native_history.py",
                                       "paired_durability.py", "lean_durability.py", "author_database.py")]
    paths.extend([matched.PILOT / "recovery.py", matched.PILOT / "probe.py", matched.DURABLE / "verify.py",
                  matched.DURABLE / "pilot/capacity.py", matched.ROOT / "conditions/conventional/tests/contract_tests.py"])
    return {str(path.relative_to(matched.ROOT)): sha(path) for path in paths} | {"experiment": sha(EXPERIMENT)}


def conventional(output):
    """Restore the archived conventional submission and its actual grading database."""
    if {name: sha(ARCHIVE / name) for name in FROZEN} != FROZEN:
        raise ValueError("Conventional control changed")
    if CONTROL["sdk"] != matched.SDK or CONTROL["scheduler"] != matched.SCHEDULER:
        raise ValueError("Conventional runtime drift")
    dispatch = read_json(ARCHIVE / "dispatch.json")
    arm = "conventional"
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        work = root / "work"
        matched.dotnet_inputs(arm, work)
        if dispatch["arm"] != arm or matched.files(work) != dispatch["source"]:
            raise ValueError("Conventional starter drift")
        subprocess.run(["git", "apply", ARCHIVE / "submission.patch"], cwd=work, check=True)
        native_history.verified_feed(work, dispatch["source"])
        # The original grade used the archived pg_dump. A fresh pg_dump of
        # the same empty seed has a different archive timestamp and digest.
        stage = root / "stage"
        folder = stage / "evidence" / arm
        folder.mkdir(parents=True)
        shutil.copyfile(ARCHIVE / "database.dump", folder / "database.dump")
        digest = FROZEN["database.dump"]
        matched.record(folder / "checkpoint.json", dict(databaseSha256=digest))
        observed = dict(dispatch, databaseSha256=digest)
        grade = matched.dotnet_grade(work, matched.SDK, tests=False, arm=arm, stage=stage)
        matched.record(output / "grade.json", grade)
        if grade["kind"] not in ("passed", "behavior"):
            raise RuntimeError(grade["kind"], grade.get("detail"))
        native = native_history.audit(work, observed, stage)
        matched.record(output / "native.json", native)
        contention = concurrency_audit.audit(work, observed, stage)
        matched.record(output / "concurrency.json", contention)
        return dict(inputs=FROZEN, sdk=matched.SDK, scheduler=matched.SCHEDULER)


def run(arm, output, build):
    """Preserve per-gate evidence and refuse a changed verifier during execution."""
    if not __debug__:
        raise RuntimeError("Run with Python assertions enabled")
    if IMAGE != SPEC["postgres"]:
        raise ValueError("PostgreSQL image drift")
    output.mkdir(parents=True)
    hashes = oracle()
    if arm == "conventional":
        source = conventional(output)
    else:
        import lean_durability
        source = lean_durability.grade(build.resolve(), output, SPEC)
    if hashes != oracle():
        raise ValueError("Oracle changed during replay")
    results = {f: sha(output / f) for f in REPORTS}
    matched.record(output / "run.json", dict(arm=arm, source=source, oracle=hashes, results=results, postgres=IMAGE))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=(*SPEC["arms"], "pair"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--build", type=Path)
    args = parser.parse_args()
    if bool(args.build) != (args.arm != "conventional"):
        parser.error("Supply --build for lean-rust or pair")
    output = args.output.resolve()
    if args.arm == "pair":
        # Keep independent, disposable databases and separate logs for both
        # arms. There are no latency or throughput scores in this comparison.
        from concurrent.futures import ThreadPoolExecutor
        output.mkdir(parents=True)
        with ThreadPoolExecutor(max_workers=2) as pool:
            tasks = [pool.submit(run, arm, output / arm, args.build) for arm in SPEC["arms"]]
            for task in tasks:
                task.result()
    else:
        run(args.arm, output, args.build)
