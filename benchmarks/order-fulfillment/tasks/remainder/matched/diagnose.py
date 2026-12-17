"""Read PostgreSQL plans for one warmed cancellation, duplicate and balance outside timing."""
import argparse
import json
from pathlib import Path
import re
import subprocess

from measure import ARMS, ENV, carried_database, compiled_host, inputs, serve, sql, provision
from cohesive_evals.evidence import dump
from grade_release import http
import sys
from sources import TASK
sys.path.insert(0, str(TASK))
from grade import get


def logs(db):
    """Capture both Docker log streams. The PostgreSQL image writes to stderr."""
    return subprocess.check_output(["docker", "logs", db], stderr=subprocess.STDOUT, text=True, timeout=30)


def scans(node):
    """Retain base-table row counts, including rows discarded by a filter."""
    if "Relation Name" in node:
        indexes = [part["Index Name"] for part in node.get("Plans", []) if "Index Name" in part]
        yield dict(table=node["Relation Name"], access=node["Node Type"], loops=node["Actual Loops"],
                   rows=node["Actual Rows"], filtered=node.get("Rows Removed by Filter", 0),
                   **({"bitmapIndexes": indexes} if indexes else {}),
                   **({"index": node["Index Name"]} if "Index Name" in node else {}))
    for child in node.get("Plans", []):
        yield from scans(child)


def summarize(log):
    """Keep plan roots and statement verbs without storing SQL or parameter values."""
    statements = re.findall(r"LOG:  (?:execute [^:]+|statement):\s*(\w+)", log)
    plans = []
    for chunk in log.split("plan:\n")[1:]:
        plan = json.JSONDecoder().raw_decode(chunk.lstrip())[0]["Plan"]
        plans.append(dict(root=plan["Node Type"], scans=list(scans(plan))))
    if not statements or not plans:
        raise ValueError("No diagnostic trace")
    return dict(statements=statements, plans=plans)


def profile(root, arm):
    """Enable tracing only on a separate restored database with the same cardinality."""
    runtime, work, archive, digest = inputs(root, arm)
    result = {}
    with compiled_host(work, environment=ENV, runtime=runtime) as (host, build):
        build.check_returncode()
        with carried_database(host, archive, digest) as db:
            provision(host, db, arm, runtime)
            sql(db, """
                ALTER DATABASE orders SET session_preload_libraries='auto_explain';
                ALTER DATABASE orders SET auto_explain.log_format='json';
                ALTER DATABASE orders SET auto_explain.log_analyze=on;
                ALTER DATABASE orders SET auto_explain.log_timing=off;
                ALTER DATABASE orders SET auto_explain.log_min_duration=0;
                ALTER DATABASE orders SET log_statement='all';
            """)
            with serve(host, runtime=runtime):
                for key in ("item0", "item1"):
                    for label in ("cancel", "duplicate", "balance"):
                        offset = len(logs(db))
                        if label == "balance":
                            reply = get(host, f"/orders/{key}/reservation-balance")
                        else:
                            reply = http(host, "cancel-remainder", key=key)
                        if reply != (200, dict(id=key, status="Cancelled", shipped=1, cancelled=2, outstanding=0)):
                            raise ValueError(reply)
                        result[label] = summarize(logs(db)[offset:])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    for arm in ARMS:
        dump(args.output / f"{arm}-plans.json", profile(args.inputs.resolve(), arm))
