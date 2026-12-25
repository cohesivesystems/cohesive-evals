"""Build and verify independent review packets and private offline execution environments."""
from contextlib import contextmanager
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import time

from cohesive_evals.evidence import read_json, sha
import run_review as controller
from turn import files

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
PARENT = BASE.parent / "native"
SCHEMA = BASE.parents[8] / "scorer/Schema.cs"
POSTGRES = "postgres@sha256:f2f98726820d0342055351c6e9d36e705f5bfffb3dd53ff556325114b08afb6d"
SDK = controller.SDK
participant = controller.agent_calibration.participant_command


def source(arm, trial, parent):
    """Require the accepted first repeat application and full readback including prior diagnostic coverage."""
    name = f"{arm}-{trial}-1"
    path = parent / "results" / (name + "-final.cs")
    row, = [r for r in read_json(parent / "results/results.json")["runs"] if r["name"] == name]
    grade = row["final"]
    if grade["source"] != sha(path):
        raise ValueError(path)
    if grade["kind"] == "unsupported":
        grade, = [r["outcome"] for r in read_json(parent / "replay.json")["rows"]
                  if name + "-final" in r["checkpoints"] and r["source"] == sha(path)]
    if grade["kind"] != "passed" or not grade["reopened"] or grade["passed"] != (77 if parent == PARENT else 84):
        raise ValueError(name)
    return path


def packet(previous, work, arm, trial, execute):
    """Preserve both application snapshots. Expose only schema DDL, never hidden fixture rows."""
    name = f"{arm}-{trial}-1"
    old = previous / name / "work"
    manifest = read_json(BASE / "manifest.json")
    prior, = [r for r in manifest["records"] if r["name"] == name]
    if files(old.parent) != prior["files"]:
        raise ValueError(name)
    for number, parent in ((21, PARENT), (22, BASE)):
        folder = work / f"s{number}"
        folder.mkdir(parents=True)
        shutil.copyfile(source(arm, trial, parent), folder / "Search.cs")
    for key in ("Contract.cs", "SDK.md"):
        if (old / key).exists():
            shutil.copyfile(old / key, work / key)
    question = (BASE / "questions.md").read_text().split(". Return only JSON", 1)[1]
    prompt = ("Review s21/Search.cs (current), s22/Search.cs (proposed) and Contract.cs. "
              "The shared contract includes the two new record types for stage 22. ")
    if execute:
        support = work / "support"
        support.mkdir()
        shutil.copyfile(HERE / "Lab.cs.txt", support / "Lab.cs")
        shutil.copyfile(HERE / (arm + ".cs.txt"), support / "Snapshot.cs")
        shutil.copyfile(HERE / "run.sh", work / "run.sh")
        shutil.copyfile(HERE / "Probe.cs.txt", work / "Probe.cs")
        shutil.copyfile(old / "packages.lock.json", support / "packages.lock.json")
        project = (old / "Search.csproj").read_text().replace("<PropertyGroup>", "<PropertyGroup><OutputType>Exe</OutputType>")
        (support / "Search.csproj").write_text(project)
        if arm == "Conventional":
            ddl, _ = SCHEMA.read_text().split("    insert into customers", 1)
            (support / "Schema.cs").write_text(ddl + '    """;\n}\n')
            shutil.copyfile(old / "SchemaChanges.cs", support / "SchemaChanges.cs")
        prompt += (HERE / "execute.md").read_text().strip()
    else:
        prompt += "Read only. Do not execute application code or edit files."
    (work.parent / "prompt.md").write_text(prompt + ' Return only JSON' + question + "\n" +
                                          (BASE / "requirement.md").read_text())


def mounts(feed):
    """Use the same read-only dependency mount as the previous implementation study."""
    return ["-v", f"{feed}:/feed:ro", "-e", "DOTNET_NOLOGO=1", "-e", "DOTNET_CLI_TELEMETRY_OPTOUT=1"]


@contextmanager
def database(container):
    """Share only this network-disabled participant's loopback with an ephemeral PostgreSQL server."""
    name = "sample-pg-" + secrets.token_hex(6)
    launch = ["docker", "run", "--rm", "-d", "--name", name, "--network", "container:" + container,
              "--user", "postgres", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
              "--memory", "512m", "--cpus", "1", "--read-only", "--tmpfs", "/tmp:rw,mode=1777",
              "--tmpfs", "/var/run/postgresql:rw,mode=1777", "--tmpfs", "/var/lib/postgresql/data:rw,mode=1777",
              "-e", "PGDATA=/var/lib/postgresql/data/pg", "-e", "POSTGRES_HOST_AUTH_METHOD=trust",
              POSTGRES, "postgres", "-p", "55432", "-c", "listen_addresses=127.0.0.1"]
    subprocess.run(launch, check=True, stdout=subprocess.DEVNULL)
    try:
        for _ in range(60):
            if subprocess.run(["docker", "exec", name, "pg_isready", "-h", "127.0.0.1", "-p", "55432",
                               "-U", "postgres"], capture_output=True).returncode == 0:
                break
            time.sleep(.5)
        else:
            raise RuntimeError("PostgreSQL sample startup failed")
        yield
    finally:
        subprocess.run(["docker", "stop", name], check=True, stdout=subprocess.DEVNULL)
