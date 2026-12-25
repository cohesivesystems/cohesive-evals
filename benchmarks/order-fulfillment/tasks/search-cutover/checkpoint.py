"""Freeze the independently completed historical import before exposing the external search requirement."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"historical"))
from verify import carried_database, compiled_host, exercise
from participant import files


def prepare(arm,work,output):
    """Replay import and restart on the arm's frozen database and retain its completed application state."""
    prior = HERE.parent/"historical/evidence"/arm/"session"
    digest = json.loads((prior/"checkpoint.json").read_text())["databaseSha256"]
    output.mkdir(parents=True,exist_ok=False)
    source = output/"work"
    shutil.copytree(work,source,ignore=shutil.ignore_patterns("bin","obj",".git"))
    dump = output/"database.dump"
    with compiled_host(source) as (host,build):
        if build.returncode:
            raise RuntimeError(build.stdout+build.stderr)
        with carried_database(host,prior/"database.dump",digest,dump) as db:
            result = exercise(host,db)
            if result["kind"] != "passed":
                raise AssertionError(result)
    record = dict(arm=arm,inputDatabaseSha256=digest,databaseSha256=hashlib.sha256(dump.read_bytes()).hexdigest(),
                  imported=result["imported"],historyPage=result["historyPage"],source=files(source))
    (output/"checkpoint.json").write_text(json.dumps(record,indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm",choices=("conventional","cohesive","cohesive-mcp"))
    parser.add_argument("work",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    prepare(args.arm,args.work.resolve(),args.output.resolve())
