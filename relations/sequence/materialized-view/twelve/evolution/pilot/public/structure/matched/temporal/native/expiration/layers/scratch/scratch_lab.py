"""Remove the prebuilt worksheet and provide only an isolated, capturable scratch directory."""
from contextlib import contextmanager, nullcontext
import io
from pathlib import Path, PurePosixPath
import secrets
import shutil
import subprocess
import tarfile

from cohesive_evals.evidence import read_json, sha
import lab

HERE = Path(__file__).resolve().parent
PARENT = lab.HERE
SUFFIXES = {".cs", ".csproj", ".sh", ".sql", ".json", ".props", ".targets", ".config", ".txt",
            ".xml", ".py", ".fs", ".fsproj", ".sln", ".slnx", ".csx", ".md", ".csv", ".tsv", ".js"}


def packet(args, slot, target):
    """Require the preceding matched packet, replacing support code with ordinary build inputs."""
    old = read_json(PARENT / "manifest.json")
    prior, = [r for r in old["records"] if r["name"] == slot["name"]]
    base = args.prior / "reading" / slot["name"]
    if lab.files(base) != prior["files"]:
        raise ValueError(slot["name"])
    work = target / "work"
    (work / "project").mkdir(parents=True)
    (work / "checks").mkdir()
    for path in ("s21/Search.cs", "s22/Search.cs", "Contract.cs", "SDK.md"):
        source = base / "work" / path
        if source.exists():
            (work / path).parent.mkdir(exist_ok=True)
            shutil.copyfile(source, work / path)
    author = args.previous / f"{slot['arm']}-{slot['trial']}-1" / "work"
    for key in ("Search.csproj", "packages.lock.json"):
        shutil.copyfile(author / key, work / "project" / key)
    prompt = (base / "prompt.md").read_text()
    instructions = (HERE / "task.md").read_text().strip()
    if slot["arm"] == "Conventional":
        for key in ("Schema.cs", "SchemaChanges.cs"):
            shutil.copyfile(base / "work/support" / key, work / "project" / key)
        instructions += "\n" + (HERE / "postgres.md").read_text().strip()
    original = (PARENT / "execute.md").read_text().strip()
    if prompt.count(original) != 1:
        raise ValueError("Prompt drift")
    (target / "prompt.md").write_text(prompt.replace(original, instructions))


def options(feed):
    """Keep sources immutable while allowing reviewers to create ephemeral code."""
    return [*lab.mounts(feed), "--tmpfs", "/work/checks:rw,exec,uid=1654,gid=1654,mode=700,size=128m"]


def capture(container, target):
    """Copy only regular text files from the isolated worksheet, never links or build products."""
    target.mkdir(parents=True)
    data = subprocess.run(["docker", "exec", container, "tar", "-C", "/work/checks",
                           "--exclude=bin", "--exclude=obj", "-cf", "-", "."], capture_output=True, check=True)
    with tarfile.open(fileobj=io.BytesIO(data.stdout)) as archive:
        for entry in archive:
            path = PurePosixPath(entry.name)
            if not entry.isfile() or path.is_absolute() or ".." in path.parts or any(p.startswith(".") for p in path.parts):
                continue
            if path.suffix.lower() not in SUFFIXES or entry.size > 2_000_000:
                continue
            content = archive.extractfile(entry).read()
            if b"\0" in content:
                continue
            content.decode("utf-8")
            dest = target / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)


@contextmanager
def sandbox(work, feed, arm):
    """Run one local control or saved check with the participant's isolation and limits."""
    container = "scratch-check-" + secrets.token_hex(6)
    command = lab.participant(container, work, lab.SDK, False, options(feed / arm / "feed"))
    subprocess.run([*command, "sleep", "600"], check=True, stdout=subprocess.DEVNULL)
    try:
        with lab.database(container) if arm == "Conventional" else nullcontext():
            yield container
    finally:
        subprocess.run(["docker", "stop", "-t", "1", container], check=True, stdout=subprocess.DEVNULL)


def execute(container, folder):
    """Install the archived source into tmpfs and run exactly the requested entry point."""
    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode="w") as archive:
        for path in sorted(folder.rglob("*")):
            if path.is_file() and not path.is_symlink():
                archive.add(path, arcname=str(path.relative_to(folder)), recursive=False)
    subprocess.run(["docker", "exec", "-i", container, "tar", "-C", "/work/checks", "-xf", "-"],
                   input=payload.getvalue(), check=True)
    return subprocess.run(["docker", "exec", container, "sh", "checks/verify.sh"],
                          capture_output=True, text=True, timeout=300)
