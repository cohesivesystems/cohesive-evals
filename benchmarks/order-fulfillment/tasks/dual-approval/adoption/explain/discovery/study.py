"""Compare independent discovery of the published reader on frozen warehouse approval repairs."""
import argparse
import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import random
import shutil
import subprocess
import time

from agent_calibration import controller, rpc
from author_session import MODEL, SECONDS, cli_mounts, observe, tool_digest
from budget import CALIBRATION
from cohesive_evals.evidence import dump, read_json, sha
from freeze_session import freeze
from mounts import extract_tool
from participant import PROJECT, files
from refresh import refresh
from sdk_release import checked
from verify_approval import SCENARIOS, membership

HERE = Path(__file__).resolve().parent
PANEL = HERE.parents[1]
IMAGE = read_json(PANEL / "pins/common.json")["sources"]["image"]
# Keep the answer key and original implementation outside all participant mounts.
CASES = {
    1: ("PartnerReservationEndpoints.cs", 'write: new("fulfillment.approve")',
        'write: new("fulfillment.write")', "authority", "writer.approve"),
    2: None,
    3: ("PartnerRecovery.cs", "if (incident.Entity.ApprovedBy == input.Actor)",
        "if (incident.Entity.ProposedBy == input.Actor)", "approval_recovery", "approval.duplicate"),
    4: ("PartnerReservation.cs", "row => row.RecoveryKey, (_, input) => input.Key",
        "row => row.RecoveryKey, (row, _) => row.ProviderKey", "approval_recovery", "approval.lost-reply"),
}


def grade(work, archive, names, destination):
    """Give each scenario a fresh database and provider. Separate build, setup and named failures."""
    results = {}
    with membership.access.application(work, archive, "--migrate-only") as run:
        for name in names:
            result = membership.evaluate(run, name, SCENARIOS)
            results[name] = result
            dump(destination / (name + ".json"), result)
            print(destination.name, name, result["kind"], result.get("assertion"), flush=True)
            if result["kind"] in ("build", "setup", "unsupported"):
                break
    return results


def original(args, number):
    """Make a private copy of the passing application with one optional fault at a unique site."""
    path = args.root / "original" / str(number)
    shutil.copytree(args.source, path)
    case = CASES[number]
    if case:
        filename, before, after, _, _ = case
        target = path / PROJECT / filename
        text = target.read_text()
        if text.count(before) != 1:
            raise ValueError("Original fault site moved")
        target.write_text(text.replace(before, after))
    return path


# Each comment describes the scope of a reader, without prescribing an expected value.
EXAMPLES = {
    "PartnerReservationEndpoints.cs": (
        '        var service = Service.Define(new("partner"),',
        "        // Inspect operations and required grants with `cohesive explain partner`."),
    "PartnerRecovery.cs": (
        '[Process("partner/approve-recovery",',
        "// Inspect branches and transaction requirements with `cohesive explain partner/approve-recovery`."),
    "PartnerReservation.cs": (
        "    internal static Transition<PartnerReservation, RecoverPartner, bool> DefineRecovery(",
        "    // Inspect guards and assignments with `cohesive explain partner-reservation/recover`."),
    "PartnerDelivery.cs": (
        "        var recover = rows.RequestEffect(inventory.Recover,",
        "        // Inspect the retry policy with `cohesive explain partner-inventory/requests/recover`."),
}


def annotate(project, *, remove=False):
    """Insert or remove one whole comment per declaration. Reject ambiguous and repeated edits."""
    for filename, (anchor, comment) in EXAMPLES.items():
        path = project / filename
        source = path.read_bytes()
        plain = anchor.encode()
        example = (comment + "\n" + anchor).encode()
        if source.count(plain) != 1 or source.count(example) != int(remove):
            raise ValueError(f"Unexpected declaration in {filename}")
        before, after = (example, plain) if remove else (plain, example)
        path.write_bytes(source.replace(before, after))


def baseline_tree(path, inline):
    """Compare the entire application with #334 after reversing just the four comments."""
    if not inline:
        return tool_digest(path)
    with TemporaryDirectory() as scratch:
        copy = Path(scratch) / "app"
        shutil.copytree(path, copy)
        annotate(copy / PROJECT, remove=True)
        return tool_digest(copy)


def prepare(args):
    """Create all four original trees before staging or grading them in separate jobs."""
    if tool_digest(args.source) != read_json(PANEL / "gpt/public.json")["submittedTree"]:
        raise ValueError("Unexpected approval submission")
    previous = read_json(HERE / "pins.json")
    for number in CASES:
        source = original(args, number)
        if tool_digest(source) != previous["cases"][str(number)]["original"]:
            raise ValueError("Different original application")
        if args.inline:
            annotate(source / PROJECT)


def controls(args):
    """Require the same counterexamples and a full clean reference run."""
    if not (args.root / "original").exists():
        prepare(args)
    for number in (1, 3, 4, 2):
        case = CASES[number]
        folder = args.root / "controls" / str(number)
        folder.mkdir(parents=True)
        source = args.root / "original" / str(number)
        results = grade(source, args.archive, [case[3]] if case else SCENARIOS, folder)
        if case:
            finding = results[case[3]]
            if finding.get("assertion") != case[4]:
                raise ValueError(f"Unconfirmed control {number}")
        elif any(item["kind"] != "passed" for item in results.values()):
            raise ValueError("Clean reference did not qualify")


CLI = "e4a20932b59ea5b051f29a2d4bcd5556d93632ba2a9ea9161a91f5e4108f3019"
EXEC = "9d81b598ee3747c960ecb3f249deeae1379fad0a5bd8700a83c5558bd3b72195"
CHECKPOINT = "b8bed1d583c32d6cace4e203ac394666856900013621d90d084db81952881fa7"


def install(args):
    """Mount the newer reader with the application's actual manifest for versioned SDK lookups."""
    checked(args.feed / "development-tools.sha256",
            "27c543ae7f8261e9eae6143b5a8e86d8b1fef5fa8f10eb815c47266a5d964118")
    directory = args.root / "cli"
    extract_tool(args.feed, "Cohesive.Sdk.Cli", directory)
    shutil.copy(args.template / "dependency-manifest.json", directory)
    script = directory / "cohesive"
    script.write_text('#!/bin/sh\nexec dotnet /opt/cohesive/Cohesive.Sdk.Cli.dll "$@"\n')
    script.chmod(0o755)
    cli_mounts("cohesive", directory, CLI)


def stage(args, numbers=(1, 3, 4, 2)):
    """Smoke-test one genuine offline export per original. Keep all answers outside the author mount."""
    mounts = cli_mounts("cohesive", args.root / "cli", CLI)
    for number in numbers:
        source = args.root / "original" / str(number)
        work = args.root / "inputs" / str(number)
        if work.exists():
            raise FileExistsError(work)
        shutil.copytree(source, work)
        shutil.copytree(args.template / "Development", work / "Development")
        for name in ("DEVELOPMENT.md", "dependency-manifest.json"):
            shutil.copyfile(args.template / name, work / name)
        refresh(source, args.template, work / "artifacts")
        command = ["docker", "run", "--rm", "--network", "none", "--read-only", "--cap-drop", "ALL",
                   "--security-opt", "no-new-privileges", "--user", "1654:1654",
                   "--tmpfs", "/tmp:rw,exec,mode=1777", "--tmpfs", "/home/app:uid=1654,gid=1654,mode=700",
                   *mounts, "-v", f"{work}:/work:ro", "-w", "/work", IMAGE]
        # Exercise the same PATH and four IDs as the participant, without sharing smoke-test traces.
        raw = subprocess.check_output([*command, "sh", "-ec",
            "for id in partner partner/approve-recovery partner-reservation/recover partner-inventory/requests/recover; "
            'do cohesive explain "$id"; done'], text=True, timeout=90)
        answers = [json.loads(line) for line in raw.splitlines()]
        if (len(answers) != 4 or any(a["freshness"] != "declared inputs match" or not a["facts"]
                                    for a in answers) or len({a["snapshotId"] for a in answers}) != 1):
            raise ValueError("Unusable starter export")
        dump(args.root / f"smoke-{number}.json", answers)
        print("Ready", number, tool_digest(work), flush=True)


def assignment():
    """Freeze two blocks, each with one shuffled turn per independent original."""
    rng = random.Random(1008)
    return [rng.sample(list(CASES), len(CASES)) for _ in range(2)]


def preflight(args):
    """Check frozen author fixtures and confirm relevant facts are reachable without handing out IDs."""
    checked(args.binary, EXEC)
    checked(args.archive / "checkpoint.json", CHECKPOINT)
    cli_mounts("cohesive", args.root / "cli", CLI)
    metadata = {}
    for number, case in CASES.items():
        starter = args.root / "inputs" / str(number)
        tree = tool_digest(starter)
        answers = read_json(args.root / f"smoke-{number}.json")
        if case:
            result = read_json(args.root / "controls" / str(number) / (case[3] + ".json"))
            if result.get("kind") != "behavioral" or result.get("assertion") != case[4]:
                raise ValueError("Expected a measured counterexample")
        else:
            # The historical all-green tree permits dispatch during the independent recheck.
            # Final reconciliation requires all fresh scenario grades too.
            reference = read_json(PANEL / "gpt/checks.json")
            if (baseline_tree(args.root / "original/2", args.inline) != reference["tree"]
                    or any(reference["scenarios"][k]["kind"] != "passed" for k in SCENARIOS)):
                raise ValueError("Unqualified reference")
        # Check CLI facts only. No inspection of the exported IR or help in the packet.
        grant = "write" if number == 1 else "approve"
        actor = "ProposedBy" if number == 3 else "ApprovedBy"
        key = "ProviderKey" if number == 4 else "parameter Key"
        expected = [f"approve-recovery process partner/approve-recovery grants [fulfillment.{grant}]",
                    f".Entity.{actor} Eq process.input.Actor) to #9",
                    f"set RecoveryKey = {key}", "retry StableIdentity, ambiguous Reconcile"]
        for fact, page in zip(expected, answers, strict=True):
            if not any(fact in line for line in page["facts"]):
                raise ValueError(f"Reader omitted {fact}")
        metadata[str(number)] = dict(tree=tree, snapshot=answers[0]["snapshotId"],
                                     original=tool_digest(args.root / "original" / str(number)))
    pins = dict(model=MODEL, digest=CLI, binary=EXEC, image=IMAGE, cases=metadata,
                prompt=sha(HERE / "task.md"), budget=CALIBRATION.limit, seconds=SECONDS,
                order=assignment(), controller=subprocess.check_output(["codex", "--version"], text=True).strip())

    if args.inline:
        previous = read_json(HERE / "pins.json")
        if pins != dict(previous, cases=metadata):
            raise ValueError("Controller, budget or task differs from #334")
        for key, case in metadata.items():
            original_pin = previous["cases"][key]
            path = args.root / "original" / key
            if (baseline_tree(path, True) != original_pin["original"]
                    or case["snapshot"] == original_pin["snapshot"]):
                raise ValueError(f"Unverified inline comparison on {key}")
    return pins


def evidence_dir(args):
    """Keep historical and inline assignments and reports separate."""
    return HERE / "inline" if args.inline else HERE


def packet():
    """Use identical neutral business wording for every turn, including the usual charged budget notice."""
    return CALIBRATION.prompt((HERE / "task.md").read_text())


async def run_one(args, block, number):
    """Start one isolated GPT author with the CLI on PATH and freeze the files after disconnecting."""
    source = args.root / "inputs" / str(number)
    name = f"{block}-{number}"
    mounts = cli_mounts("cohesive", args.root / "cli", CLI)
    await author(args.root, args.binary, name, source, packet(), mounts)


async def author(root, binary, name, source, prompt, mounts, *, reader=None):
    """Run a disconnected turn with only the assigned mounts, retaining even truncated submissions."""
    session = root / "sessions" / name
    work = session / "work"
    shutil.copytree(source, work)
    dispatch = dict(source=files(work), prompt=prompt, model=MODEL, image=IMAGE)
    if reader is not None:
        if bool(mounts) != bool(reader):
            raise ValueError("CLI assignment does not match actual mounts")
        dispatch["reader"] = reader
    dump(session / "dispatch.json", dispatch)
    async with controller(work, binary, MODEL, None, writable=True, extra_args=mounts,
                          image=IMAGE) as (app, _, thread, env, exposed):
        start = asyncio.get_running_loop().time()
        turn = await rpc(app, 5, "turn/start", dict(threadId=thread, environments=env,
            sandboxPolicy=dict(type="externalSandbox", networkAccess="restricted"),
            input=[dict(type="text", text=prompt, text_elements=[])]))
        report = await observe(app, thread, turn["turn"]["id"], session, start, CALIBRATION)
    dump(session / "session.json", dict(report, tools=exposed))
    if report["stop"] not in ("completed", "wall-budget", "token-budget"):
        raise RuntimeError(f"Controller failed at {name}")
    freeze(source, session, root / "frozen" / name, source_only=True)
    print(name, report["stop"], flush=True)


async def launch(args):
    """Refuse drift or repeated launches. Retain failed slots without replacing authors."""
    if preflight(args) != read_json(evidence_dir(args) / "pins.json"):
        raise ValueError("Changed environment")
    (args.root / "sessions").mkdir()
    for block, numbers in enumerate(assignment(), 1):
        jobs = [run_one(args, block, n) for n in numbers]
        results = await asyncio.gather(*jobs, return_exceptions=True)
        for result in results:
            if isinstance(result, BaseException):
                raise result


def prepare_replay(args, name):
    """Reconstruct only the C# changes on the original application and verify every source byte."""
    target = args.root / "replay" / name
    archived = args.root / "frozen" / name
    work = args.root / "sessions" / name / "work"
    if not target.exists():
        shutil.copytree(args.root / "original" / name[-1], target)
        patch = (archived / "submission.patch").read_bytes()
        if patch:
            subprocess.run(["git", "apply", "--no-index", "--allow-empty",
                            "--include=src/Fulfillment.Application/*.cs"], cwd=target, input=patch, check=True)

    def sources(folder):
        """Ignore temporary builds, which are recreated inside the trusted grader."""
        return {p: digest for p, digest in files(folder / PROJECT).items()
                if p.endswith(".cs") and not {"bin", "obj"}.intersection(Path(p).parts)}

    if sources(target) != sources(work):
        raise ValueError(f"Reconstruction mismatch for {name}")
    return target


def replay(args):
    """Run the 14 live checks once per distinct submitted application tree, with explicit cache provenance."""
    cache = args.root / "graded"
    cache.mkdir(exist_ok=True)
    clean = tool_digest(args.root / "original/2")
    for folder in sorted((args.root / "frozen").iterdir()):
        target = prepare_replay(args, folder.name)
        digest = tool_digest(target)
        print(folder.name, digest, flush=True)
        if digest != clean and not (cache / digest).exists():
            destination = cache / digest
            destination.mkdir()
            grade(target, args.archive, SCENARIOS, destination)


def pin(args):
    """Record a development assignment separately from dispatch."""
    dump(evidence_dir(args) / "pins.json", preflight(args))


def start(args):
    """Run eight independent author sessions with four concurrent workspaces at most."""
    asyncio.run(launch(args))


if __name__ == "__main__":
    actions = dict(install=install, prepare=prepare, controls=controls, stage=stage, pin=pin, start=start, replay=replay)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inline", action="store_true")
    parser.add_argument("step", choices=actions)
    for name in ("root", "source", "template", "archive", "feed", "binary"):
        parser.add_argument(name, type=lambda value: Path(value).resolve())
    args = parser.parse_args()
    actions[args.step](args)
