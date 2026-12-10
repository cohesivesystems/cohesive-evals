"""Control the forecasting test double from outside the participant and collect its exact request ledger."""
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
from reservation_partner import external_service


def calls(node):
    """Return input JSON, HTTP disposition and actual model score for every physical invocation in arrival order."""
    script=("import sqlite3,json; db=sqlite3.connect('/tmp/predictions.sqlite'); "
            "print(json.dumps([[json.loads(f),s,r] for f,s,r in db.execute('SELECT features,status,risk FROM calls ORDER BY serial')]))")
    return json.loads(subprocess.check_output(["docker","exec",node,"python","-c",script],text=True))


@contextmanager
def predictor(host,output=None):
    """Provide the same private versioned model to each candidate, optionally archiving its authoring requests."""
    script=Path(__file__).resolve().parent.parent/"predictive/predictor.py"
    with external_service(host,script,8383) as node:
        yield node
        if output:
            output.write_text(json.dumps(calls(node),indent=2)+"\n")


def control(node, barrier, enabled):
    """Toggle a private outage or a specific revision barrier without exposing a control route to the candidate."""
    if barrier!="unavailable" and not (barrier.startswith("delay-") and barrier[6:].isdigit()):
        raise ValueError("Invalid forecast barrier")
    op="touch()" if enabled else "unlink()"
    subprocess.run(["docker","exec",node,"python","-c",f"from pathlib import Path; Path('/tmp/{barrier}').{op}"],check=True)
