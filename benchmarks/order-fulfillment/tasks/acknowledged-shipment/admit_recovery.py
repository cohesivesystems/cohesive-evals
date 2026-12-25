"""Admit the retained warehouse, a real approved planner result and a tested local-only durable SDK feed."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"shipment-planner"))
from verify_planner import carried_database, compiled_host, gateway, post, serve
from participant import files, stage_packages


def prepare(arm, work, result_root, release, cache):
    """Prove the current published planner still returns the carried decision; freeze source, database and packages."""
    previous = HERE.parent/"shipment-planner/evidence"/arm
    facts = json.loads((previous/"checkpoint.json").read_text())
    source = result_root/arm/"work"
    shutil.copytree(work, source, ignore=shutil.ignore_patterns("obj","bin"))
    lock = HERE/("conventional.lock.json" if arm == "conventional" else "cohesive.lock.json")
    # The NuGet cache is only an input to staging. Offline locked restore checks the full package graph.
    with tempfile.TemporaryDirectory() as tmp:
        staging = Path(tmp)
        stage_packages(lock, release, cache, staging)
        for package in staging.glob("*.nupkg"):
            dest = source/"packages"/package.name
            if dest.exists() and dest.read_bytes() != package.read_bytes():
                raise ValueError(f"Conflicting package bytes for {package.name}")
            shutil.copyfile(package, dest)
    archive = previous/"database.dump"
    evidence = HERE/"evidence"/arm
    evidence.mkdir(parents=True,exist_ok=False)
    env = {"Planner__Endpoint":"http://127.0.0.1:8484", "Planner__Model":"dispatch-planner",
           "Shippable__PositionKey":facts["fixturePositionKey"]}
    with compiled_host(source,environment=env) as (host,build):
        build.check_returncode()
        with carried_database(host, archive, facts["databaseSha256"], logical=True), gateway(host,evidence/"planning.jsonl"),serve(host):
            status, plan = post(host,"legacy",2)
            if (status,plan) != (200,dict(orderId="legacy",requested=2,shipNow=1,supervisorReview=1)):
                raise RuntimeError(f"Carried planner failed to produce approved unit: {(status,plan)}")
    shutil.copyfile(archive,evidence/archive.name)
    digest=hashlib.sha256((evidence/archive.name).read_bytes()).hexdigest()
    if digest != facts["databaseSha256"]:
        raise ValueError("Carried warehouse digest changed")
    facts.update(source=files(source), previousApprovedPlan=plan, schedulerImage=json.loads(
        (HERE.parents[1]/"durability/dependency-manifest.json").read_text())["schedulerImage"])
    (evidence/"checkpoint.json").write_text(json.dumps(facts,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm")
    for name in ("work","result_root","release","cache"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    prepare(args.arm,args.work.resolve(),args.result_root.resolve(),args.release.resolve(),args.cache.resolve())
