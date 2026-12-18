"""Qualify the published preflight probes on disposable copies of the #352 applications."""
import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from author_database import CONNECTION
from cohesive_evals.evidence import dump, read_json
from grade_release import command, DLL, PROJECT
from mounts import extract_tool
from sdk_release import checked, upgrade
from trial import apply
from verify_expiry import WrongObservation
from verify_pause import access, CHECKPOINT, evaluate, panel, tool_digest

FOLDER = Path(__file__).resolve().parent / "fresh"
DATA = FOLDER / "check"
SDK = read_json(DATA / "sdk.json")
FROZEN = "90bb85216f8254458d0e22ba39c4adb53fa2d298cfcbc69056cabe6ca76157c9"
CONTROLS = {"initialize": "1-cli", "handle": "2-source"}
CASES = ("1-cli", "2-source", "initialize", "handle", "1-source", "2-cli")


def stage(work, source, feed, case):
    """Verify the whole submitted tree before applying the opt-in adapter and any named control."""
    slot = CONTROLS.get(case, case)
    records = read_json(checked(FOLDER / "results.json", FROZEN))
    expected = next(row["tree"] for row in records if row["slot"] == slot)
    if tool_digest(source / slot) != expected:
        raise ValueError(f"Wrong frozen input for {slot}")
    shutil.copytree(source / slot, work)
    apply(work, DATA / f"{slot}.patch")
    if case in CONTROLS:
        apply(work, DATA / f"{case}.patch")
    # Keep opt-in local to this project. The authored code runs unchanged on normal startup.
    target = work / PROJECT / "Directory.Build.targets"
    with target.open("x") as output:
        output.write("<Project><PropertyGroup><CohesiveCheck>true</CohesiveCheck></PropertyGroup></Project>")
    upgrade(work, feed, SDK["previous"], SDK["manifest"], SDK["tools"])
    extract_tool(feed, "Cohesive.Sdk.Cli", work / "tool")
    return expected


def check(host):
    """Run the real CLI with PostgreSQL writes disabled and keep invocation errors separate."""
    response = command(host, "env", f"ConnectionStrings__Orders={CONNECTION};Options=-c default_transaction_read_only=on",
                       "dotnet", "tool/Cohesive.Sdk.Cli.dll", "check", "--project",
                       f"{PROJECT}/Fulfillment.Application.csproj", check=False)
    report = json.loads(response.stdout)
    return {"exit": response.returncode, **report}


def observe(run, case):
    """Exercise actual startup at two sites before probing persisted state on that same fixture."""
    def probe(client, partner, record, database):
        """Keep earlier startup failures and never seed a missing row from the grader."""
        result = command(client.host, "dotnet", DLL, "--migrate-only", check=False)
        if result.returncode:
            cause = next((code for code in ("42601", "expr.result.typeMismatch") if code in result.stderr), None)
            if cause is None:
                raise RuntimeError(result.stderr[-750:])
            return dict(setup=cause, preflight=check(client.host))
        # Reuse the independent business schedule. Its first failed assertion remains evidence.
        try:
            scope = panel(None)["control.scope"](client, partner, record, database)
        except WrongObservation as error:
            scope = error.result
        return dict(scope=scope, preflight=check(client.host))

    evidence = run(probe, migrate=False)
    if case in ("2-source", "handle"):
        for name in ("pause.approve", "pause.order.approve"):
            evidence[name] = evaluate(run, name, panel(None))
    return evidence


def main():
    """Grade one slot or all six. Do not mix results from different SDK or source revisions."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "feed", "archive", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("cases", nargs="*")
    args = parser.parse_args()
    checked(args.archive / "checkpoint.json", CHECKPOINT)
    args.output.mkdir(parents=True, exist_ok=True)
    for case in args.cases or CASES:
        if case not in CASES:
            parser.error("unknown case")
        path = args.output / f"{case}.json"
        if path.exists():
            raise FileExistsError(path)
        with TemporaryDirectory() as temporary:
            work = Path(temporary) / "app"
            tree = stage(work, args.source, args.feed, case)
            with access.application(work, args.archive, "--migrate-only") as run:
                evidence = observe(run, case)
            dump(path, dict(tree=tree, revision=SDK["revision"], **evidence))
            print(case, evidence.get("preflight", {}).get("exit"), flush=True)


if __name__ == "__main__":
    main()
