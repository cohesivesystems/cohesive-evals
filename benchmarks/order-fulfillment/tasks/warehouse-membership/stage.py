"""Pin the three author inputs and add the same staffing authority to each restored checkpoint."""
import argparse
from pathlib import Path
import shutil
import subprocess

from author_database import carried_database
from cohesive_evals.evidence import dump, read_json, sha
from participant import files
from sdk_release import checked

HERE = Path(__file__).resolve().parent
PARENTS = HERE.parent / "driver/evidence/settlement-01/settlement"


def prepare(run, arm):
    """Install staffing data in a disconnected database, leaving the old applications and ledgers intact."""
    archive = PARENTS / ("conventional" if arm == "conventional" else "cohesive-mcp") / "input"
    target = run / "stage/evidence" / arm
    target.mkdir(parents=True)
    metadata = read_json(archive / "checkpoint.json")
    for artifact, field in [("provider-ledger.json", "providerSha256"), ("search.tar.gz", "searchSha256"),
                            ("payment-ledger.json", "paymentSha256")]:
        shutil.copyfile(checked(archive / artifact, metadata[field]), target / artifact)
    snapshot = target / "database.dump"
    host = subprocess.check_output(["docker", "run", "-d", "--rm", "--network", "none", "--read-only",
                                    "--cap-drop", "ALL", "--user", "1654:1654", metadata["authorImage"],
                                    "sleep", "infinity"], text=True).strip()
    try:
        with carried_database(host, archive / "database.dump", metadata["databaseSha256"], snapshot) as db:
            subprocess.run(["docker", "exec", "-i", db, "psql", "-U", "postgres", "-d", "orders", "-v",
                            "ON_ERROR_STOP=1"], input=(HERE / "authority.sql").read_bytes(), check=True)
    finally:
        subprocess.run(["docker", "stop", "-t", "1", host], check=True)
    metadata["databaseSha256"] = sha(snapshot)
    metadata["source"] = files(run / "inputs" / arm / "work")
    dump(target / "checkpoint.json", metadata)


def stage(run):
    """Reuse the same database bytes, code and SDK on the CLI and MCP arms."""
    prepare(run, "conventional")
    prepare(run, "cohesive")
    if files(run / "inputs/cohesive/work") != files(run / "inputs/cohesive-mcp/work"):
        raise ValueError("Cohesive source inputs differ")
    shutil.copytree(run / "stage/evidence/cohesive", run / "stage/evidence/cohesive-mcp")
    task = (HERE / "task.md").read_text().replace("[partner operations](../partner-access/task.md)", "partner operations")
    (run / "stage/task.md").write_text(task + "\n" + (HERE / "environment.md").read_text())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    stage(parser.parse_args().run.resolve())
