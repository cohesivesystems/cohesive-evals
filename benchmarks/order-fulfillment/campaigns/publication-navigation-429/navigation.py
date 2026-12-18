"""Freeze #429 inputs and dispatch five isolated pairs using the #421 author and grader."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import subprocess
import sys

from qualify_navigation import BASE, HERE, SDK, assets, prior, read_json, record, sha
from author_session import publication_mounts

ARMS = {name: (name, prior.CS) for name in ("standard", "guided")}
BUDGET = prior.BUDGET


def schedule():
    """Randomize order within five simultaneous pairs of matched SDK sessions."""
    for row in prior.blocks([prior.MODEL], ["publication-telemetry"], list(ARMS), 5, 429):
        yield dict(row, condition=row["arm"], arm=prior.CS)


def pins(root, binary):
    """Check application, stores, controller and discovery against the #421 improved deployment."""
    old = read_json(BASE / "pins.json")
    shared = dict(model=prior.MODEL, seconds=prior.SECONDS, tokens=BUDGET.limit, policy=BUDGET.name,
                  controller=subprocess.check_output(["codex", "--version"], text=True).strip(),
                  execServer=sha(binary), task=sha(prior.TASK / "task.md"),
                  harness={key: sha(prior.TASK / key) for key in old["harness"]},
                  repeat=sha(HERE.parent / "publication-observation-1060/repeat.py"),
                  runtime=sha(prior.LIVE / "runtime_tools.py"), performance=sha(prior.PERF / "performance_tools.py"),
                  controllerSource=sha(HERE.parents[3] / "cohesive_evals/harness/codex.py"))
    for key, value in shared.items():
        if value != old[key]:
            raise ValueError(f"Changed #421 input {key}")
    settings = {}
    for name in ARMS:
        folder = root / name
        fixed, _, _, overview = prior.inputs(folder, True)
        for key in ("tree", "search", "database", "snapshot"):
            if fixed[key] != old["shared"][key]:
                raise ValueError(f"Changed {key}")
        if overview != old["overview"] or prior.tool_digest(folder / "tools") != old["distribution"]["improved"]:
            raise ValueError("Discovery drift")
        stage = folder / "stages" / prior.CS
        checkpoint = read_json(stage / "evidence" / prior.CS / "checkpoint.json")
        if checkpoint["databasePreparation"] != "vacuum-analyze" or checkpoint["publicationTools"] != assets(name):
            raise ValueError("Unexpected fixture or tools")
        publication_mounts(stage / "tools", assets(name))
        outcome = read_json(folder / "qualified.json")["outcome"]
        match = re.fullmatch(r"PUBLICATION_TEST passed scans=(\d+)", outcome)
        if not match or not 0 < int(match[1]) <= 48000:
            raise ValueError("Missing qualified control")
        task = (stage / "task.md").read_text()
        packet = (folder / "prompt.txt").read_text()
        if not packet.startswith(BUDGET.prompt(task)):
            raise ValueError("Unexpected prompt framing")
        if name == "guided":
            suffix = "\n" + (HERE / "navigation.md").read_text()
            if task.count(suffix) != 1:
                raise ValueError("Missing guide")
            packet = packet.replace(suffix, "", 1)
        common = "\n" + (HERE / "testing.md").read_text()
        if packet.count(common) != 1 or packet.replace(common, "", 1) != baseline(root):
            raise ValueError("Unmatched task")
        settings[name] = dict(stage=fixed["stage"], prompt=sha(folder / "prompt.txt"),
                              control=outcome, tools=assets(name))
    if read_json(root / "order.json") != list(schedule()):
        raise ValueError("Order drift")
    drivers = {name: sha(prior.TASK.parent / "driver" / name)
               for name in ("transfer.py", "author_database.py", "author_session.py")}
    return dict(shared, application=old["shared"]["tree"], sdk=old["sdk"], discovery=prior.REVISION,
                tools=prior.tools("improved"), image=SDK, database=old["shared"]["database"],
                search=old["shared"]["search"], drivers=drivers, conditions=settings,
                runner=sha(Path(__file__)), fixture=sha(HERE / "qualify_navigation.py"))


def baseline(root):
    """Verify the unchanged standard prompt before comparing the two additions."""
    path = root / "standard-prompt.txt"
    if sha(path) != read_json(BASE / "pins.json")["prompt"]:
        raise ValueError("Wrong original prompt")
    return path.read_text()


def rows(root, order):
    """Reject delivery or grading mismatches while retaining unsuccessful submissions."""
    for slot, item in enumerate(order):
        name = item["condition"]
        folder = root / name
        saved = folder / "frozen" / item["id"]
        if not (saved / "metrics.json").exists():
            continue
        dispatch = read_json(saved / "dispatch.json")
        if dispatch["packet"] != (folder / "prompt.txt").read_text():
            raise ValueError("Prompt drift")
        if dispatch["databasePreparation"] != "vacuum-analyze" or dispatch["publicationTools"] != assets(name):
            raise ValueError("Incorrect dispatch")
        expected = (prior.MODEL, BUDGET.name, BUDGET.limit, prior.SECONDS)
        if tuple(dispatch[k] for k in ("model", "tokenPolicy", "tokens", "seconds")) != expected:
            raise ValueError("Incorrect protocol")
        if sorted(read_json(saved / "session.json")["tools"]["cohesive"]) != prior.tools("improved"):
            raise ValueError("Incorrect discovery deployment")
        yield dict(condition=name, **prior.audit(folder, slot, item))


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
    order = list(schedule())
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
            with ThreadPoolExecutor(max_workers=2) as pool:
                for start in range(0, len(order), 2):
                    list(pool.map(launch, [start, start + 1]))
                    record(root / "partial.json", list(rows(root, order)))
        elif mode == "run":
            slot = int(sys.argv[4])
            item = order[slot]
            prior.run_trial(root / item["condition"], binary, slot, item, fixed, BUDGET, runtime=True, performance=True)
        else:
            raise ValueError("Expected prepare, batch or run")
