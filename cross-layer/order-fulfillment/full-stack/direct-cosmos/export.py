"""Export the last stock and review rows before physically removing PostgreSQL from the warehouse."""
import json
from pathlib import Path
import subprocess
import time
from uuid import uuid4


def extract(archive):
    """Restore a disposable database and return the two finite read sets needed at cutover."""
    name = "warehouse-export-" + uuid4().hex
    subprocess.run(["docker", "run", "--rm", "-d", "--network", "none", "--name", name,
                    "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "postgres:18"], check=True)
    try:
        for _ in range(100):
            if subprocess.run(["docker", "exec", name, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"], capture_output=True).returncode == 0:
                break
            time.sleep(.1)
        with archive.open("rb") as data:
            subprocess.run(["docker", "exec", "-i", name, "pg_restore", "-U", "postgres", "-d", "postgres",
                            "--exit-on-error", "--no-owner"], stdin=data, check=True)
        query = """SELECT json_build_object(
            'stock', (SELECT json_agg(s ORDER BY location,sku) FROM picking_stock s),
            'reviews', (SELECT json_agg(json_build_object('id',id::text,'lineId',line_id,
                'previousOrderId',previous_order_id,'orderId',order_id) ORDER BY id)
                FROM warehouse_reviews JOIN warehouse_moves USING(id)))"""
        return json.loads(subprocess.check_output(["docker", "exec", name, "psql", "-U", "postgres", "-Atc", query]))
    finally:
        subprocess.run(["docker", "stop", name], check=True)


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    exports = [extract(root.parent / "cosmos-source/evidence" / arm / "database.dump")
               for arm in ("conventional", "cohesive", "cohesive-mcp")]
    if not exports[0] == exports[1] == exports[2]:
        raise ValueError("The inherited arms disagree on stock or review facts")
    (root / "starter/carried.json").write_text(json.dumps(exports[0], indent=2) + "\n")
