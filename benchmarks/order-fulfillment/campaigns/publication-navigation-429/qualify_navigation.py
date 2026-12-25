"""Stage the two #429 treatments and exercise the actual test command on disposable restores."""
from pathlib import Path
import secrets
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "publication-defaults-421"
sys.path.insert(0, str(BASE))
import defaults as prior
from author_session import publication_mounts
from author_database import carried_database, CONNECTION
from cohesive_evals.harness.sandbox import participant_command, SDK
from checkpoint import record, read_json, sha

SHELL = {"bash": "af955ef55333c8fc9c5aa50df91ad1a629d9a79a9afa125cd5e9629585f78015",
         "rg": "51407f46525cf368f99011044fae7aa00912dce6467731f97bb7cf423e2bd702"}


def assets(name):
    """Identify the common runner and the two opt-in Linux executables."""
    return {"publication-test": sha(HERE / "publication-test"), **(SHELL if name == "guided" else {})}


def stage(root, archive, name):
    """Copy verified #421 inputs without carrying any author solutions forward."""
    source = archive / "improved"
    old = read_json(BASE / "pins.json")
    packet = source / "stages" / prior.CS / "task.md"
    prompt = archive / "standard-prompt.txt"
    if sha(packet) != old["shared"]["packet"] or sha(prompt) != old["prompt"]:
        raise ValueError("Wrong #421 task")
    folder = root / name
    folder.mkdir()
    for key in ("trees", "control", "stages", "tools"):
        shutil.copytree(source / key, folder / key)
    for key in ("inspection.json", "packages.json", "reference.json", "parity.json"):
        shutil.copyfile(source / key, folder / key)
    stage_dir = folder / "stages" / prior.CS
    tests = (HERE / "testing.md").read_text()
    guide = (HERE / "navigation.md").read_text() if name == "guided" else ""
    task = packet.read_text() + "\n" + tests + ("\n" + guide if guide else "")
    (stage_dir / "task.md").write_text(task)
    if not prompt.read_text().startswith(packet.read_text()):
        raise ValueError("Unexpected packet framing")
    (folder / "prompt.txt").write_text(task + prompt.read_text()[len(packet.read_text()):])
    tools = stage_dir / "tools"
    tools.mkdir()
    for key in assets(name):
        binary = HERE / key if key == "publication-test" else root / "shell" / key
        shutil.copy2(binary, tools / key)
    path = stage_dir / "evidence" / prior.CS / "checkpoint.json"
    record(path, dict(read_json(path), publicationTools=assets(name), databasePreparation="vacuum-analyze"))
    # Adapt only the reference's final message to the new reporting convention.
    program = next((folder / "control/tests").glob("*/Program.cs"))
    line = 'Console.WriteLine($"Warehouse publication and telemetry passed ({entries:N0} PostgreSQL scan entries).");'
    if program.read_text().count(line) != 1:
        raise ValueError("Control changed")
    program.write_text(program.read_text().replace(line, 'Console.WriteLine($"PUBLICATION_SCANS={entries}");'))


def execute(folder, work, guided):
    """Run one behavioral suite with the author's offline environment and a new database."""
    stage_dir = folder / "stages" / prior.CS
    parent = stage_dir / "evidence" / prior.CS
    checkpoint = read_json(parent / "checkpoint.json")
    mounts = publication_mounts(stage_dir / "tools", checkpoint["publicationTools"])
    env = ["-e", "DOTNET_CLI_HOME=/tmp/dotnet", "-e", "NUGET_PACKAGES=/tmp/nuget",
           "-e", "DOTNET_CLI_TELEMETRY_OPTOUT=1", "-e", "ConnectionStrings__Orders=" + CONNECTION]
    host = "publication-test-" + secrets.token_hex(6)
    launch = participant_command(host, work, SDK, False, [*env, *mounts])
    subprocess.run([*launch, "sleep", "infinity"], check=True, stdout=subprocess.DEVNULL)
    try:
        subprocess.run(["docker", "exec", host, "cp", "-R", "/work", "/tmp/work"], check=True)
        if guided:
            subprocess.run(["docker", "exec", host, "sh", "-lc",
                            "rg --version && test $(echo {a,b} | wc -w) = 2"], check=True)
        with carried_database(host, parent / "database.dump", checkpoint["databaseSha256"],
                              vacuum_analyze=checkpoint["databasePreparation"] == "vacuum-analyze"):
            return subprocess.run(["docker", "exec", "-w", "/tmp/work", host, "publication-test"],
                                  capture_output=True, text=True, timeout=220)
    finally:
        subprocess.run(["docker", "stop", "-t", "1", host], check=True, stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    root, archive = map(Path, sys.argv[1:])
    for name in ("standard", "guided"):
        folder = root / name
        if not folder.exists():
            stage(root, archive, name)
        result = execute(folder, folder / "control", name == "guided")
        print(name, result.stdout, result.stderr, flush=True)
        result.check_returncode()
        record(folder / "qualified.json", dict(outcome=result.stdout.strip()))
