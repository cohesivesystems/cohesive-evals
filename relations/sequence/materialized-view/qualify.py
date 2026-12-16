"""Build each Load Search checkpoint and require its matched defect to fail a named check."""

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[2]))

from cohesive_evals.errors import AdapterError
from cohesive_evals.evidence import dump, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run
from scorer.defects import CHECKS, TARGET, seed, storage_fault

MONGO = "mongo:8.0"


class VerdictError(Exception):
    """A completed check disagreed with its qualification expectation."""

    def __init__(self, assertion, detail):
        """Identify the unexpected verdict without conflating it with a launcher error."""
        super().__init__(detail)
        self.assertion = assertion


@contextmanager
def mongo(session):
    """Start a companion on loopback and remove its anonymous volumes even on failure."""
    name = session.container + "-mongo"
    capture("docker", "run", "-d", "--name", name, "-p", "127.0.0.1::27017", MONGO)
    try:
        port = capture("docker", "port", name, "27017/tcp").rsplit(":", 1)[1]
        yield port, capture("docker", "inspect", name, "--format", "{{.Image}}")
    finally:
        capture("docker", "rm", "-fv", name)


def verify_packages():
    """Reject missing or modified SDK packages before either schedule starts."""
    for line in (ROOT / "sdk/SHA256SUMS").read_text().splitlines():
        expected, filename = line.split()
        if sha(ROOT / "sdk" / filename) != expected:
            raise AdapterError("configuration", f"Package mismatch for {filename}")


def build_locked(folder, variant, *options):
    """Restore and build a staged reference, retaining a separate log for setup failures."""
    with (folder / "build.log").open("w") as log:
        props = ("-m:1", f"-p:Variant={variant}", *options)
        run("dotnet", "restore", *props, "--locked-mode", "--source", ROOT / "sdk",
            "--source", "https://api.nuget.org/v3/index.json", "-p:NuGetAudit=false",
            cwd=folder, stdout=log, stderr=subprocess.STDOUT)
        try:
            run("dotnet", "build", "--no-restore", "-c", "Release", *props,
                "-p:UseSharedCompilation=false", cwd=folder, stdout=log, stderr=subprocess.STDOUT)
        except AdapterError as error:
            if isinstance(error.__cause__, subprocess.CalledProcessError):
                raise AdapterError("build", f"See {log.name}") from error
            raise


def compile_case(folder, variant, stage, defect):
    """Compile only the selected source in a clean directory and retain build diagnostics."""
    folder.mkdir()
    shutil.copy(ROOT / "LoadSearch.csproj", folder)
    shutil.copy(ROOT / "Contract.cs", folder)
    shutil.copy(ROOT / "locks" / f"{variant}.json", folder / "packages.lock.json")
    (folder / "scorer").mkdir()
    shutil.copy(ROOT / "scorer/obligations.json", folder / "scorer")
    for path in (ROOT / "scorer").glob("*.cs"):
        shutil.copy(path, folder / "scorer")
    (folder / "references").mkdir()
    ref = folder / "references" / f"{variant}.cs"
    source = (ROOT / "references" / ref.name).read_text()
    ref.write_text(seed(source, variant, stage) if defect else source)
    build_locked(folder, variant, f"-p:Stage={stage}")
    return sha(ref)


def run_scorer(session, port, folder, database, log, *extra):
    """Run an isolated fixture and distinguish unsupported observations from failed checks."""
    with log.open("w") as stream:
        try:
            run("dotnet", "bin/Release/net10.0/LoadSearch.dll", session.port, port, database, *extra,
                cwd=folder, stdout=stream, stderr=subprocess.STDOUT)
        except AdapterError as error:
            if "NotSupportedException" in log.read_text():
                raise AdapterError("unsupported", f"See {log}") from error
            raise


def score(session, port, folder, stage, fault):
    """Use a fresh database per execution. Propagate incomplete observations as nonbehavioral."""
    database = folder.name.lower().replace("-", "_")
    capture("docker", "exec", session.container, "createdb", "-U", "postgres", database)
    extra = ("--fault", fault) if fault else ()
    log = folder / "run.log"
    run_scorer(session, port, folder, database, log, *extra)
    result = json.loads(log.read_text())
    if set(result) != {check["id"] for check in CHECKS.values() if check["stage"] <= stage}:
        raise AdapterError("protocol", f"Incomplete result in {log}")
    return result


def main():
    """Run all stages by default, preserving logs and complete verdicts outside the repository."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--stage", type=int, choices=TARGET)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.is_relative_to(ROOT.parents[2]):
        parser.error("Choose a new directory outside the repository")
    with verification_run(output, "load-search", VerdictError) as session, mongo(session) as (port, image):
        inputs = [ROOT / path for path in ("Contract.cs", "LoadSearch.csproj", "qualify.py", "scorer/defects.py", "scorer/obligations.json")]
        inputs.extend(sorted((ROOT / "scorer").glob("*.cs")))
        inputs.extend(sorted((ROOT / "locks").glob("*.json")))
        hashes = {str(path.relative_to(ROOT)): sha(path) for path in inputs}
        verify_packages()
        records = []
        for stage in [args.stage] if args.stage else TARGET:
            for variant in ("Conventional", "Cohesive"):
                for defect in (False, True):
                    fault = storage_fault(variant, stage) if defect else None
                    mode = "storage-check" if fault else "defect" if defect else "reference"
                    session.condition = f"{variant}-{stage}-{mode}"
                    folder = output / session.condition
                    digest = compile_case(folder, variant, stage, defect)
                    checks = score(session, port, folder, stage, fault)
                    failures = [key for key, value in checks.items() if value != "passed"]
                    print(session.condition, failures, flush=True)
                    target = TARGET[stage]["id"] if defect else None
                    records.append(dict(condition=session.condition, referenceSha256=digest,
                                        target=target, storageFault=fault, checks=checks))
                    dump(output / "observations.json", records)
                    if (defect and target not in failures) or (not defect and failures):
                        raise VerdictError(target or failures[0], str(checks))
        session.report(dict(mongoImage=MONGO, mongoImageId=image, sdkManifest=sha(ROOT / "sdk/SHA256SUMS"),
                            dotnet=capture("dotnet", "--version"), inputs=hashes, cases=records))


if __name__ == "__main__":
    main()
