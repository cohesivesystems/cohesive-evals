"""Dispatch one calibrated GPT author on the qualified TypeScript starting fixture."""
import argparse
import asyncio
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from preview_release import CAMPAIGN, NODE, ROOT
from author_database import POSTGRES_ENV, carried_database, seed_for
from freeze_session import freeze
from grade_release import command, compiled_host, exercise
from author_session import CALIBRATION, author, record, temporal_service
from participant import files
from cohesive_evals.harness.budget import Meter, token_updates
from cohesive_evals.harness.activity import activity, category, measure
from cohesive_evals.evidence import read_json, sha

ARMS = read_json(CAMPAIGN)["conditions"]


def prepare(arm, output, *, packages=None, image=None):
    """Stage only verified participant inputs and expose locked packages above the writable tree."""
    output.mkdir(parents=True, exist_ok=False)
    roots = output / "inputs"
    work = roots / arm
    source = ROOT / "conditions" / arm
    evidence = read_json(CAMPAIGN.parent / "evidence" / f"{arm}.json")
    shutil.copytree(source, work, ignore=shutil.ignore_patterns("node_modules", "dist"))
    if evidence["kind"] != "passed" or files(work) != evidence["source"]:
        raise ValueError("TypeScript input does not match the qualified preview")
    if packages:
        for name in ("package.json", "package-lock.json"):
            shutil.copyfile(packages / name, work / name)
    record(roots / "inputs.json", {arm: files(work)})
    return roots, qualify_image(work, image)


def qualify_image(work, image=None):
    """Build a pinned Node environment if needed and run the starter tests offline."""
    # Node and npm resolve parent dependencies without putting a link in the submitted tree.
    if image is None:
        dockerfile = (work / "Dockerfile").read_text() + "\nRUN ln -s /opt/preview/node_modules /node_modules\n"
        image = subprocess.check_output(["docker", "build", "-q", "-f", "-", str(work)],
                                        input=dockerfile, text=True, timeout=300).strip()
    subprocess.run(["docker", "run", "--rm", "--network", "none", "--user", "1654:1654",
                    "--read-only", "--tmpfs", "/tmp:rw,exec,mode=1777", "-e", "HOME=/tmp",
                    "-v", f"{work}:/input:ro", image, "sh", "-ec",
                    "cp -R /input /tmp/work && cd /tmp/work && npm --offline test"], check=True, timeout=120)
    return image


def grade(work, image, *, tests=False, temporal_image=None, test_timeout=120):
    """Use a fresh build and original archive for each independent observation."""
    env = dict(POSTGRES_ENV, HOME="/tmp", npm_config_offline="true")
    if temporal_image:
        env["TEMPORAL_ADDRESS"] = "127.0.0.1:7233"
    with compiled_host(work, image=image, runtime=NODE, environment=env) as (name, build):
        if build.returncode:
            return dict(kind="build", detail=(build.stdout + build.stderr)[-2400:])
        with carried_database(name, *seed_for("conventional")), temporal_service(name, temporal_image):
            if tests:
                result = command(name, "npm", "test", check=False, timeout=test_timeout)
                return dict(kind="passed" if not result.returncode else "failed",
                            exitCode=result.returncode, output=(result.stdout + result.stderr)[-4000:])
            try:
                return exercise(name, ["--migrate"], runtime=NODE)
            except subprocess.CalledProcessError as error:
                if error.cmd[-1] == "--migrate":
                    return dict(kind="migration", detail=(error.stdout + error.stderr)[-2400:])
                raise
            except RuntimeError as error:
                if str(error).startswith("Host readiness failed"):
                    return dict(kind="startup", detail=str(error))
                raise


def audit_events(source, target):
    """Keep usage, termination and tool outcomes without publishing private controller content."""
    with source.open() as events, target.open("x") as audit:
        for line in events:
            event = json.loads(line)
            method = event["method"]
            params = event["params"]
            if method == "thread/tokenUsage/updated":
                observed = {"tokenUsage": params["tokenUsage"]}
            elif method == "turn/completed":
                observed = {"turn": {"status": params["turn"]["status"]}}
            elif method == "item/completed" and params["item"]["type"] in ("commandExecution", "fileChange"):
                item = params["item"]
                observed = {"item": {k: item[k] for k in ("type", "exitCode", "status", "durationMs") if k in item}}
                if item["type"] == "commandExecution":
                    if "category" in item:
                        # Claude already discarded the raw shell request at the stream boundary.
                        metrics = activity(item["category"], item["outputBytes"])
                    else:
                        metrics = measure(category(item.get("command")), item.get("aggregatedOutput"))
                    observed["item"].update(metrics)
            else:
                continue
            audit.write(json.dumps(dict(method=method, params=observed)) + "\n")


def assess(arm, output, destination, *, stage=None, grader=grade, policy=CALIBRATION, sdk=None, native_audit=None,
           caller_audit=None, concurrency_audit=None):
    """Freeze only source changes, reapply them and grade the exact reconstructed submission."""
    source = output / "trees" / arm / "work" if stage else output / "inputs" / arm
    session = output / "session"
    dispatch = read_json(session / "dispatch.json")
    if stage:
        admitted = read_json(stage / "evidence" / arm / "checkpoint.json")
        digest = admitted["databaseSha256"]
    else:
        admitted = read_json(CAMPAIGN.parent / "evidence" / f"{arm}.json")
        digest = seed_for("conventional")[1]
    if (dispatch["arm"] != arm or dispatch["source"] != admitted["source"]
            or dispatch["databaseSha256"] != digest):
        raise ValueError("Dispatch does not match the qualified inputs")
    checkpoint = read_json(session / "checkpoint.json")
    if sha(session / "database.dump") != checkpoint["databaseSha256"]:
        raise ValueError("Final database archive has changed")
    with tempfile.TemporaryDirectory() as tmp:
        clean = Path(tmp) / "session"
        clean.mkdir()
        for filename in ("session.json", "dispatch.json", "database.dump", "checkpoint.json"):
            shutil.copyfile(session / filename, clean / filename)
        audit_events(session / "events.jsonl", clean / "events.jsonl")
        work = clean / "work"
        ignore = shutil.ignore_patterns("bin", "obj") if sdk else shutil.ignore_patterns("dist", "node_modules")
        shutil.copytree(session / "work", work, symlinks=True, ignore=ignore)
        record(clean / "grade.json", dict(kind="pending"))
        frozen = Path(tmp) / "evidence"
        freeze(source, clean, frozen, context_lines=2)
        replay = Path(tmp) / "replay"
        shutil.copytree(source, replay)
        patch = frozen / "submission.patch"
        # Git accepts empty context lines without a space and replays the original file bytes.
        patch.write_text(patch.read_text().replace("\n \n", "\n\n"))
        if patch.stat().st_size:
            subprocess.run(["git", "apply", str(patch)], cwd=replay, check=True)
        if files(replay) != files(work):
            raise ValueError("Patch replay differs from the submitted sources")
        saved = read_json(frozen / "session.json")
        meter = Meter(policy)
        for update in token_updates(frozen / "events.jsonl.gz"):
            meter.update(*update)
        if saved["stop"] not in ("completed", "token-budget", "wall-budget"):
            raise ValueError("Provider failure cannot be graded as a participant submission")
        if meter.usage != saved["usage"] or meter.summary() != saved["budget"]:
            raise ValueError("Saved usage differs from replay of the controller events")
        for filename, tests in (("grade.json", False), ("tests.json", True)):
            try:
                result = grader(replay, sdk or dispatch["authorImage"], tests=tests)
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                result = dict(kind="setup", detail=str(error))
            record(frozen / filename, result)
            print(arm, filename, result["kind"], flush=True)
        if native_audit is not None:
            # Keep scheduler observations on the same reconstructed files, outside both HTTP grades.
            history = native_audit(replay, dispatch, stage)
            record(frozen / "native.json", dict(patchSha256=sha(patch),
                   dispatchSha256=sha(frozen / "dispatch.json"), **history))
            print(arm, "native.json", history["compliance"], history["kind"], flush=True)
        for filename, audit in (("callers.json", caller_audit), ("concurrency.json", concurrency_audit)):
            if audit is not None:
                result = audit(replay, dispatch, stage)
                record(frozen / filename, dict(patchSha256=sha(patch),
                       dispatchSha256=sha(frozen / "dispatch.json"), **result))
                print(arm, filename, result["kind"], flush=True)
        shutil.copytree(frozen, destination)


def main():
    """Start a new session, leaving setup failures outside the behavioral grader."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=ARMS)
    parser.add_argument("binary", type=Path, help="Linux exec server, also checked on grading")
    parser.add_argument("output", type=Path)
    parser.add_argument("--grade-to", type=Path, help="Grade an existing output without dispatching another turn")
    parser.add_argument("--durable", action="store_true", help="Use the G0 recovery task and verifier")
    args = parser.parse_args()
    task = ROOT / "durability/typescript/task.md" if args.durable else None
    output = args.output.resolve()
    if args.grade_to:
        if sha(args.binary) != read_json(output / "session/dispatch.json")["execServerSha256"]:
            raise ValueError("Exec server differs from dispatch")
        packet = read_json(output / "session/dispatch.json")["packet"]
        expected = task or Path(__file__).with_name("partial-release.md")
        if not packet.startswith(CALIBRATION.prompt(expected.read_text())):
            raise ValueError("Task differs from dispatch")
        grader = grade
        if args.durable:
            import sys
            sys.path.insert(0, str(task.parent))
            from recovery import grade as grader
        assess(args.arm, output, args.grade_to.resolve(), grader=grader)
        return
    roots, image = prepare(args.arm, output)
    asyncio.run(author(args.arm, roots, args.binary.resolve(), output / "session", None, None,
                       policy=CALIBRATION, node_image=image, node_task=task))


if __name__ == "__main__":
    main()
