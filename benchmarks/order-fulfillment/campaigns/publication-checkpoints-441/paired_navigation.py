"""Freeze the #441 common shell protocol and dispatch five isolated navigation pairs."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import re
import subprocess
import sys

from controls import ARMS, BASE, COMMON, CUE, HERE, prior, read_json, record, sha
from author_session import publication_mounts
from cohesive_evals.harness.sandbox import SDK

BUDGET = prior.BUDGET
REVISION = "41c7792c6802ddf8e1020724300e8e9bb86a53bf"


def conditions(root):
    """Keep historical navigation arms separate from the ranked-only repair comparison."""
    if root is not None and (root / "conditional.json").exists():
        from conditional import POLICIES
        return POLICIES
    return tuple(ARMS)


def schedule(root=None):
    """Use a repeat per concurrent pair and a fresh session directory per arm."""
    names = conditions(root)
    seed = 467 if "conditional" in names else 441
    for item in prior.blocks([prior.MODEL], ["publication-telemetry"], list(names), 5, seed):
        yield dict(item, condition=item["arm"], arm=prior.CS)


def inventory(name):
    """Add only the opt-in navigation tool to the approved MCP inventory."""
    return sorted(prior.tools("improved") + (["navigate"] if name != "standard" else []))


def assets(root):
    """Verify the original pinned shell and derive optional late-build assets from reviewed files."""
    baseline = read_json(BASE / "pins.json")["conditions"]["guided"]["tools"]
    if not (root / "verification.json").exists():
        return baseline
    from late_build import verified_assets
    return verified_assets(root, baseline)


def pins(root, binary):
    """Reject differences beyond the cue and the reviewed source view before dispatch."""
    old = read_json(BASE / "pins.json")
    revision = (root / "revision").read_text().strip()
    gate = {}
    if revision == "91ac16b6f806b183c798476a204925f340d3cc1b":
        archive = read_json(root / "archive-check.json")
        if (archive["revision"], archive["requests"], archive["keyword"], archive["recovered"],
                archive["negatives"], archive["exact"]) != (revision, 12, 5, 7, 3, 3):
            raise ValueError("Missing ranked search validation")
        gate["archive"] = archive
        gate["archiveRunner"] = sha(HERE.parent / "publication-ranked-451/archived.py")
    elif revision != REVISION:
        raise ValueError("Wrong SDK release")
    protocol = dict(model=prior.MODEL, seconds=prior.SECONDS, tokens=BUDGET.limit, policy=BUDGET.name,
                    image=SDK, controller=subprocess.check_output(["codex", "--version"], text=True).strip(),
                    execServer=sha(binary), task=sha(prior.TASK / "task.md"),
                    harness={key: sha(prior.TASK / key) for key in old["harness"]},
                    repeat=sha(HERE.parent / "publication-observation-1060/repeat.py"),
                    runtime=sha(prior.LIVE / "runtime_tools.py"), performance=sha(prior.PERF / "performance_tools.py"))
    if any(old[k] != v for k, v in protocol.items()) or read_json(root / "order.json") != list(schedule(root)):
        raise ValueError("Protocol drift")
    if (root / "verification.json").exists():
        gate["verification"] = read_json(root / "verification.json")
        gate["verificationReport"] = sha(HERE / "evidence.py")
    notice = ""
    if (root / "repair.json").exists():
        from repair_phase import NOTICE, HERE as REPAIR
        gate["repair"] = read_json(root / "repair.json")
        if gate["repair"] != dict(percent=20, threshold=32000, verifier=sha(REPAIR / "repair_phase.py")):
            raise ValueError("Changed repair policy")
        notice = "\n" + NOTICE + "\n"
    if (root / "conditional.json").exists():
        from conditional import NOTICE, HERE as POLICY
        gate["conditional"] = read_json(root / "conditional.json")
        if gate["conditional"] != dict(policy=sha(POLICY / "conditional.py"), seed=467):
            raise ValueError("Changed conditional policy")
        notice = "\n" + NOTICE + "\n"
    settings = {}
    standard = None
    for name in conditions(root):
        folder = root / name
        fixed, tools, data, overview = prior.inputs(folder, True)
        if (fixed["tree"], fixed["database"], fixed["search"]) != (old["application"], old["database"], old["search"]):
            raise ValueError("Wrong starter")
        stage = folder / "stages" / prior.CS
        asset = assets(root)
        checkpoint = read_json(stage / "evidence" / prior.CS / "checkpoint.json")
        if checkpoint.get("repairPolicy") != (name if "conditional" in gate else None):
            raise ValueError("Unexpected repair policy")
        if (checkpoint["publicationTools"] != asset or checkpoint["databasePreparation"] != "vacuum-analyze"
                or checkpoint["retainPublicationPasses"] is not True):
            raise ValueError("Unmatched test support")
        publication_mounts(stage / "tools", asset)
        text = (folder / "prompt.txt").read_text()
        if not text.startswith(BUDGET.prompt((stage / "task.md").read_text())):
            raise ValueError("Task drift")
        addition = "\n" + COMMON + (" " + CUE if name != "standard" else "") + "\n"
        if notice:
            if checkpoint.get("repairReservePercent") != 20 or text.count(notice) != 1:
                raise ValueError("Missing budget notice")
            text = text.replace(notice, "")
        if text.count(addition) != 1 or hashlib.sha256(text.replace(addition, "").encode()).hexdigest() != old["conditions"]["standard"]["prompt"]:
            raise ValueError("Prompt drift")
        control = read_json(folder / "qualified.json")["outcome"]
        match = re.fullmatch(r"PUBLICATION_TEST passed scans=(\d+)", control)
        if not match or not 0 < int(match[1]) <= 48000:
            raise ValueError("Unqualified control")
        if name != "standard":
            source = folder / "trees" / prior.CS / "work/src/Fulfillment.Application"
            for host in ("Cohesive.Sdk.Cli", "Cohesive.Adapters.Mcp.Development"):
                for path in source.glob("*.cs"):
                    if tools.pop(f"{host}/application-source/{path.name}") != sha(path):
                        raise ValueError("Navigation source drift")
        shared = tools, data, overview, fixed["snapshot"]
        if standard is not None and standard != shared:
            raise ValueError("Mismatched discovery files")
        standard = shared
        settings[name] = dict(stage=fixed["stage"], prompt=sha(folder / "prompt.txt"),
                              distribution=prior.tool_digest(folder / "tools"), control=control, inventory=inventory(name))
    if "conditional" in gate:
        for key in ("prompt", "distribution", "inventory"):
            if settings["conditional"][key] != settings["unconditional"][key]:
                raise ValueError(f"Unmatched {key}")
    return dict(protocol, sdk=old["sdk"], discovery=revision, **gate, application=old["application"],
                overview=overview, shell=asset, conditions=settings, runner=sha(Path(__file__)),
                fixture=sha(HERE / "controls.py"), controllerSource=sha(HERE.parents[3] / "cohesive_evals/harness/codex.py"),
                drivers={key: sha(prior.TASK.parent / "driver" / key) for key in [*old["drivers"], "passing_source.py"]})


def rows(root, order):
    """Check dispatch flags, actual inventory, transcripts and official metrics."""
    for slot, item in enumerate(order):
        name = item["condition"]
        folder = root / name
        saved = folder / "frozen" / item["id"]
        if not (saved / "metrics.json").exists():
            continue
        dispatch = read_json(saved / "dispatch.json")
        if dispatch.get("repairPolicy") != (name if (root / "conditional.json").exists() else None):
            raise ValueError("Incorrect repair policy")
        if dispatch.get("repairReservePercent") != (20 if (root / "repair.json").exists() else None):
            raise ValueError("Incorrect repair reserve")
        if dispatch["packet"] != (folder / "prompt.txt").read_text():
            raise ValueError("Unexpected packet")
        if (dispatch["publicationTools"] != assets(root)
                or dispatch["databasePreparation"] != "vacuum-analyze" or not dispatch["retainPublicationPasses"]):
            raise ValueError("Incorrect test setup")
        if (dispatch["model"], dispatch["tokens"], dispatch["tokenPolicy"], dispatch["seconds"]) != (
                prior.MODEL, BUDGET.limit, BUDGET.name, prior.SECONDS):
            raise ValueError("Changed controller settings")
        if sorted(read_json(saved / "session.json")["tools"]["cohesive"]) != inventory(name):
            raise ValueError("Incorrect tools")
        yield dict(condition=name, **prior.audit(folder, slot, item))


def verify_pair(start):
    """Replay sealed submissions serially, including edits after the last visible shell command."""
    subprocess.run([sys.executable, HERE / "evidence.py", root, "replay", str(start), str(start + 1)],
                   check=True)


def launch(slot):
    """Spawn a separate controller process and never overwrite an earlier attempt."""
    item = order[slot]
    folder = root / item["condition"]
    if (folder / "frozen" / item["id"] / "metrics.json").exists():
        return
    print(slot, item["id"], flush=True)
    with (root / f"slot-{slot}.log").open("x") as log:
        subprocess.run([sys.executable, __file__, root, binary, "run", str(slot)],
                       check=True, stdout=log, stderr=log)


if __name__ == "__main__":
    root, binary = map(Path, sys.argv[1:3])
    order = list(schedule(root))
    mode = sys.argv[3]
    if mode == "prepare":
        if (root / "pins.json").exists():
            raise FileExistsError("Already frozen")
        record(root / "order.json", order)
        record(root / "pins.json", pins(root, binary))
    else:
        fixed = read_json(root / "pins.json")
        if pins(root, binary) != fixed:
            raise ValueError("Campaign drift")
        if mode == "batch":
            checks = []
            with ThreadPoolExecutor(max_workers=2) as pool, ThreadPoolExecutor(max_workers=1) as verifier:
                for start in range(0, len(order), 2):
                    list(pool.map(launch, [start, start + 1]))
                    record(root / "partial.json", list(rows(root, order)))
                    if "verification" in fixed:
                        checks.append(verifier.submit(verify_pair, start))
                for check in checks:
                    check.result()
        elif mode == "run":
            slot = int(sys.argv[4])
            item = order[slot]
            fixed["tools"] = inventory(item["condition"])
            prior.run_trial(root / item["condition"], binary, slot, item, fixed, BUDGET, runtime=True, performance=True)
        else:
            raise ValueError("Expected prepare, batch or run")
