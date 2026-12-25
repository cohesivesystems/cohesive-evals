"""Produce a bounded, deterministic export from the verified synthetic database before authoring."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tasks/publication-telemetry"))
from checkpoint import DOTNET, carried_database, compiled_host, read_json, record, sha
from rollback import scalar

# One representative order per location. No evaluator keys, expected outcomes or fault settings.
SAMPLES = """
SELECT jsonb_agg(to_jsonb(sample) ORDER BY sample.location)
FROM (
    SELECT DISTINCT ON (a.location) a.location, a.order_id, a.priority, l.id AS line_id, l.sku,
           l.quantity, l.quantity_milli, s.units, s.units_milli, o.status, o.remaining, o.released, o.shipping_hold
    FROM picking_assignment a JOIN picking_line l USING(order_id)
    JOIN picking_stock s ON s.location=a.location AND s.sku=l.sku
    JOIN cohesive_orders o ON o.order_id=a.order_id
    ORDER BY a.location, a.priority DESC, a.order_id, l.id LIMIT 8
) sample
"""


def export(root, sdk):
    """Read metadata and whitelisted rows on a disposable restore. Install identical copies outside /work."""
    source = root / "trees/cohesive-mcp/work"
    prior = root / "stages/cohesive-mcp/evidence/cohesive-mcp"
    digest = read_json(prior / "checkpoint.json")["databaseSha256"]
    script = sdk / "src/Cohesive.Sdk.Discovery/postgres-inspection.sql"
    with compiled_host(source, runtime=DOTNET) as (host, build):
        build.check_returncode()
        with carried_database(host, prior / "database.dump", digest) as db:
            data = json.loads(scalar(db, script.read_text()))
            rows = json.loads(scalar(db, SAMPLES))
    if len(rows) != 8 or len({row["location"] for row in rows}) != 8:
        raise ValueError("Expected eight distinct sample locations")
    data["fixtures"] = {"picking": rows}
    data["source"] = "Starting warehouse dump sha256:" + digest
    for tool in ("Cohesive.Sdk.Cli", "Cohesive.Adapters.Mcp.Development"):
        target = root / "tools" / tool / "cohesive.database.json"
        record(target, data)
    record(root / "inspection.json", dict(database=digest, export=sha(target), sql=sha(script),
                                         relations=len(data["relations"]), samples=len(rows)))


if __name__ == "__main__":
    export(*map(Path, sys.argv[1:]))
