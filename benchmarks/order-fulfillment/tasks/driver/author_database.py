"""Bind the inherited PostgreSQL fixture to one disconnected author's loopback interface."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import secrets
import subprocess
import time

FIXTURES = Path(__file__).resolve().parent / "evidence/inherited"
IMAGE = "sha256:742f40ea20b9ff2ff31db5458d127452988a2164df9e17441e191f3b72252193"
POSTGRES_ENV = dict(PGHOST="127.0.0.1", PGPORT="5432", PGDATABASE="orders", PGUSER="postgres",
                    PGPASSWORD="fixture-only")
CONNECTION = "Host={PGHOST};Port={PGPORT};Database={PGDATABASE};Username={PGUSER};Password={PGPASSWORD}".format(
    **POSTGRES_ENV)


@contextmanager
def empty_database(participant, *, logical=False, isolated_admin=False):
    """Start a blank PostgreSQL instance sharing only the disconnected participant's loopback."""
    network = subprocess.check_output(["docker", "inspect", "-f", "{{.HostConfig.NetworkMode}}", participant],
                                      text=True).strip()
    if network != "none":
        raise ValueError("A participant database requires a disconnected participant")
    name = "carried-pg-" + secrets.token_hex(6)
    credentials = ["-e", "POSTGRES_PASSWORD=fixture-only"]
    if isolated_admin:
        credentials = ["-e", "POSTGRES_PASSWORD=" + secrets.token_urlsafe(32),
                       "-e", "POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256"]
    subprocess.run(["docker", "run", "--rm", "-d", "--name", name, "--network", f"container:{participant}",
                    *credentials, "-e", "POSTGRES_DB=orders",
                    IMAGE, "-c", "listen_addresses=127.0.0.1", *(["-c", "wal_level=logical"] if logical else [])], check=True, stdout=subprocess.DEVNULL)
    try:
        for _ in range(150):
            ready = subprocess.run(["docker", "exec", name, "pg_isready", "-h", "127.0.0.1", "-d", "orders"],
                                   stdout=subprocess.DEVNULL)
            if ready.returncode == 0:
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("Carried database did not become ready")
        yield name
    finally:
        subprocess.run(["docker", "stop", name], check=True, stdout=subprocess.DEVNULL)


@contextmanager
def carried_database(participant, snapshot, digest, final_dump=None, *, logical=False, exclude_dump_data=(), vacuum_analyze=False):
    """Restore a checked archive and optionally dump it, omitting explicitly named nonportable table data."""
    if hashlib.sha256(snapshot.read_bytes()).hexdigest() != digest:
        raise ValueError("Inherited database hash does not match the admitted seed")
    with empty_database(participant, logical=logical) as name:
        with snapshot.open("rb") as data:
            subprocess.run(["docker", "exec", "-i", name, "pg_restore", "-U", "postgres", "-d", "orders",
                            "--exit-on-error", "--single-transaction"], stdin=data, check=True)
        if vacuum_analyze:
            # Match the warehouse grader before the author can create any database clones.
            subprocess.run(["docker", "exec", name, "psql", "-U", "postgres", "-d", "orders",
                            "-v", "ON_ERROR_STOP=1", "-c", "VACUUM ANALYZE;"],
                           check=True, stdout=subprocess.DEVNULL)
        yield name
        if final_dump:
            tmp = final_dump.with_suffix(".partial")
            with tmp.open("xb") as data:
                subprocess.run(["docker", "exec", name, "pg_dump", "-U", "postgres", "-Fc",
                                *(f"--exclude-table-data={table}" for table in exclude_dump_data), "orders"],
                               check=True, stdout=data)
            tmp.replace(final_dump)


def seed_for(arm):
    """Resolve the arm's initial archive and digest from the independent restore evidence."""
    record = json.loads((FIXTURES / "report.json").read_text())["conditions"][arm]
    return FIXTURES / record["snapshot"], record["sha256"]
