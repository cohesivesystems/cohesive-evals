"""Stage the #451 arms with identical author-facing clean builds after a test pass."""
import hashlib
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile

from controls import prior, read_json, record, sha, ARMS
from qualify_navigation import publication_mounts, participant_command, SDK, carried_database, CONNECTION

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "publication-navigation-429"
CHECK = HERE / "verify-tests.sh"
EXPECTED = ["unchanged", "CS8752", "deduplicated", "repaired", "deleted"]


def runner():
    """Mark successful in-workspace commands only. Replay copies run outside /work."""
    body = (BASE / "publication-test").read_text()
    marker = "printf 'PUBLICATION_TEST passed"
    if body.count(marker) != 1:
        raise ValueError("Unexpected test command")
    return body.replace(marker, 'if [ "$PWD" = /work ]; then /bin/sh /etc/profile.d/verify-tests.sh remember; fi\n' + marker)


def assets(baseline):
    """Pin both verification files alongside the original archive shell and search tool."""
    if sha(BASE / "publication-test") != baseline["publication-test"]:
        raise ValueError("Unrecognized publication-test")
    return {**baseline, "publication-test": hashlib.sha256(runner().encode()).hexdigest(),
            CHECK.name: sha(CHECK)}


def verified_assets(root, baseline):
    """Fail closed on a changed verifier or incomplete archived controls."""
    pins = assets(baseline)
    if read_json(root / "verification.json") != dict(controls=EXPECTED, tools=pins, staging=sha(Path(__file__))):
        raise ValueError("Missing late verification controls")
    return pins


def stage(root, archive):
    """Copy qualified inputs only and leave all previous sessions behind."""
    old = read_json(HERE.parent / "publication-ranked-451/pins.json")
    for key in ("revision", "archive-check.json"):
        shutil.copyfile(archive / key, root / key)
    pins = assets(old["shell"])
    for name in ARMS:
        source = archive / name
        target = root / name
        target.mkdir(exist_ok=True)
        if (target / "runs").exists():
            raise ValueError("Already dispatched")
        for key in ("trees", "control", "stages", "tools"):
            if not (target / key).exists():
                shutil.copytree(source / key, target / key)
        for key in ("inspection.json", "packages.json", "reference.json", "prompt.txt", "parity.json"):
            shutil.copyfile(source / key, target / key)
        if (sha(target / "prompt.txt") != old["conditions"][name]["prompt"]
                or prior.tool_digest(target / "tools") != old["conditions"][name]["distribution"]):
            raise ValueError("Changed author packet or SDK")
        stage_dir = target / "stages" / prior.CS
        tools = stage_dir / "tools"
        shutil.copy2(CHECK, tools / CHECK.name)
        (tools / "publication-test").write_text(runner())
        path = stage_dir / "evidence" / prior.CS / "checkpoint.json"
        record(path, dict(read_json(path), publicationTools=pins))
    return pins


def exercise(root, archive, pins):
    """Recreate the observed #451 test-only regression using disposable source and database."""
    stage_dir = root / "indexed/stages" / prior.CS
    parent = stage_dir / "evidence" / prior.CS
    mounts = publication_mounts(stage_dir / "tools", pins)
    session = archive / "indexed/runs" / read_json(archive / "order.json")[6]["id"]
    host = "check-late-" + secrets.token_hex(6)
    env = ["-e", "DOTNET_CLI_HOME=/tmp/dotnet", "-e", "NUGET_PACKAGES=/tmp/nuget",
           "-e", "DOTNET_CLI_TELEMETRY_OPTOUT=1", "-e", "ConnectionStrings__Orders=" + CONNECTION]

    def shell(command, expected=None):
        """Validate visibility and preservation of the command exit status in a login shell."""
        result = subprocess.run(["docker", "exec", host, "/bin/sh", "-lc", command],
                                text=True, capture_output=True, timeout=225)
        output = result.stdout + result.stderr
        if result.returncode or (expected and expected not in output) or (not expected and "LATE_BUILD" in output):
            raise ValueError(output[-1800:])
        return output

    with tempfile.TemporaryDirectory(dir=root) as tmp:
        work = Path(tmp) / "work"
        shutil.copytree(session / "passes/pass-0000/work", work)
        project = Path("tests/Publication.Tests/Program.cs")
        original = (work / project).read_text()
        subprocess.run([*participant_command(host, work, SDK, True, env + mounts), "sleep", "infinity"],
                       check=True, stdout=subprocess.DEVNULL)
        try:
            with carried_database(host, parent / "database.dump", read_json(parent / "checkpoint.json")["databaseSha256"],
                                  vacuum_analyze=True):
                shell("publication-test", "PUBLICATION_TEST passed scans=")
                shell("touch tests/Publication.Tests/Program.cs")
                (work / project).write_text((session / "work" / project).read_text())
                if "CS8752" not in shell("true", "LATE_BUILD failed"):
                    raise ValueError("Expected archived compiler diagnostic")
                shell("true")
                (work / project).write_text(original)
                shell("true", "LATE_BUILD passed")
                shell("mv tests/Publication.Tests/Publication.Tests.csproj /tmp/removed", "LATE_BUILD missing-project")
        finally:
            subprocess.run(["docker", "stop", "-t", "1", host], check=True, stdout=subprocess.DEVNULL)
    record(root / "verification.json", dict(controls=EXPECTED, tools=pins, staging=sha(Path(__file__))))


if __name__ == "__main__":
    root, archive = map(Path, sys.argv[1:])
    exercise(root, archive, stage(root, archive))
