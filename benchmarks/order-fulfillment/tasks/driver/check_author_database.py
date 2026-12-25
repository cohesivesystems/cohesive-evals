"""Check the public inherited order by running each application inside its author's network namespace."""
import argparse
import json
from pathlib import Path
import secrets
import subprocess

from author_database import CONNECTION, carried_database, seed_for
from participant import SDK


def check(workspaces, output):
    """Build each frozen app and read its restored row solely through participant-side loopback."""
    results={}
    for arm in ("conventional","cohesive","cohesive-mcp"):
        name="seed-read-"+secrets.token_hex(5)
        subprocess.run(["docker","run","--rm","-d","--name",name,"--network","none","--read-only",
            "--user","1654:1654","--cap-drop","ALL","--security-opt","no-new-privileges",
            "--tmpfs","/tmp:rw,exec,mode=1777","--tmpfs","/home/app:uid=1654,gid=1654,mode=700",
            "-e","DOTNET_CLI_HOME=/tmp/dotnet","-e","NUGET_PACKAGES=/tmp/nuget","-e","ConnectionStrings__Orders="+CONNECTION,
            "-v",f"{workspaces / arm}:/input:ro",SDK,"sleep","infinity"],check=True)
        try:
            archive,digest=seed_for(arm)
            with carried_database(name,archive,digest):
                response=subprocess.check_output(["docker","exec",name,"bash","-ec","""
mkdir /tmp/work; cp -R /input/. /tmp/work; cd /tmp/work
dotnet build src/Fulfillment.Application -m:1 -p:RestoreLockedMode=true >/tmp/build.log
dotnet src/Fulfillment.Application/bin/Debug/net10.0/Fulfillment.Application.dll --urls http://127.0.0.1:5088 >/tmp/host.log 2>&1 &
for i in $(seq 1 100); do
    if curl -fsS http://127.0.0.1:5088/orders/legacy/shipping 2>/dev/null; then exit 0; fi
    sleep 0.1
done
cat /tmp/host.log >&2
exit 1
"""],timeout=150)
                state=json.loads(response)
                if state != dict(id="legacy", status="Packed", held=True, remaining=3):
                    raise AssertionError(f"{arm}: unexpected inherited order {state}")
                results[arm]=dict(seed=digest,observed=state)
        finally:
            subprocess.run(["docker","stop",name],check=True)
    output.write_text(json.dumps(results,indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspaces", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    check(args.workspaces.resolve(), args.output.resolve())
