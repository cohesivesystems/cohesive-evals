"""Carry each frozen ranked session database through its qualified rank implementation into historical load."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"ranked"))
from qualify import carried_database, compiled_host, exercise, sql
from participant import files
from fixture import stage


def prepare(work, arm, output):
    """Restore the final session, apply its disclosed repair, and export the verified 120-order working set."""
    previous = HERE.parent/"ranked/evidence"/arm/"session"
    digest = json.loads((previous/"checkpoint.json").read_text())["databaseSha256"]
    output.mkdir(parents=True,exist_ok=False)
    source = output/"work"
    shutil.copytree(work,source,ignore=shutil.ignore_patterns("bin","obj",".git"))
    if arm != "conventional":
        subprocess.run(["git","apply","--no-index",str(HERE/"export-query.patch")],cwd=source,check=True)
    dump = output/"database.dump"
    with compiled_host(source) as (host,build):
        if build.returncode:
            raise RuntimeError(build.stdout+build.stderr)
        with carried_database(host,previous/"database.dump",digest,dump) as db:
            if arm != "conventional":
                sql(db,(HERE.parent/"ranked/repairs/read-model.sql").read_text())
            result = exercise(host,db)
            stage(host,db)
            if result["kind"] != "passed":
                raise AssertionError(result)
    record = dict(arm=arm,inputDatabaseSha256=digest,databaseSha256=hashlib.sha256(dump.read_bytes()).hexdigest(),
                  ranked=result,source=files(source))
    (output/"checkpoint.json").write_text(json.dumps(record,indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work",type=Path)
    parser.add_argument("arm",choices=("conventional","cohesive","cohesive-mcp"))
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    prepare(args.work.resolve(),args.arm,args.output.resolve())
