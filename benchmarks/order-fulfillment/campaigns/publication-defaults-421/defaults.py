"""Compare discovery deployments against identical #417 application bytes and clarified headers."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "publication-sdk-417"
sys.path.insert(0, str(BASE))
from compare import ARMS, BUDGET, CS, LIVE, MODEL, PERF, SECONDS, TASK, audit, blocks, inputs
from compare import read_json, record, run_trial, sha, tool_digest
from adoption import adoption
from report import report, run_replays

REVISION = "c3d728e680f824fbe12d39c82e77f958c745e2ab"


def schedule():
    """Shuffle within five independent pairs, retaining the same grading arm."""
    for item in blocks([MODEL], ["publication-telemetry"], list(ARMS), 5, 421):
        yield dict(item, condition=item["arm"], arm=CS)


def tools(condition):
    """Expose the previous inventory plus the single new live tool in treatment."""
    names = [*read_json(BASE / "pins.json")["tools"], "lookup_many"]
    if condition == "improved":
        names.append("cloning")
    return sorted(names)


def clarify(text):
    """Apply the shared encoding clarification exactly once to a frozen packet."""
    anchor = "A version is an opaque string."
    if text.count(anchor) != 1:
        raise ValueError("Unexpected header contract")
    return text.replace(anchor, (HERE / "headers.txt").read_text().strip())


def prepare(root, archive):
    """Bind the common prompt and both staged tasks to the approved previous cohort."""
    old = read_json(BASE / "pins.json")
    prompt = archive / "standard-prompt.txt"
    packet = archive / "improved/stages" / CS / "task.md"
    if sha(prompt) != old["prompt"] or sha(packet) != old["improved"]["packet"]:
        raise ValueError("Wrong #417 archive")
    for name in ARMS:
        (root / name / "stages" / CS / "task.md").write_text(clarify(packet.read_text()))
    (root / "standard-prompt.txt").write_text(clarify(prompt.read_text()))
    record(root / "order.json", list(schedule()))


def pins(root, binary):
    """Reject unqualified tools or changes to controller, source, task, budget or stores."""
    old = read_json(BASE / "pins.json")
    protocol = dict(model=MODEL, seconds=SECONDS, tokens=BUDGET.limit, policy=BUDGET.name,
                    controller=subprocess.check_output(["codex", "--version"], text=True).strip(),
                    execServer=sha(binary), task=sha(TASK / "task.md"),
                    harness={key: sha(TASK / key) for key in old["harness"]},
                    repeat=sha(HERE.parent / "publication-observation-1060/repeat.py"),
                    runtime=sha(LIVE / "runtime_tools.py"), performance=sha(PERF / "performance_tools.py"),
                    controllerSource=sha(HERE.parents[3] / "cohesive_evals/harness/codex.py"),
                    drivers={name: sha(TASK.parent / "driver" / name) for name in old["drivers"]})
    for key, value in protocol.items():
        if old[key] != value:
            raise ValueError(f"Changed #417 input {key}")
    left, _, data, digest = inputs(root / "previous", True)
    right, _, other, overview = inputs(root / "improved", True)
    if left != right or data != other or digest != overview or digest != old["overview"]:
        raise ValueError("Mismatched starting assets")
    for key in ("tree", "snapshot", "database", "search"):
        if left[key] != old["improved"][key]:
            raise ValueError(f"Changed {key}")
    dist = {name: tool_digest(root / name / "tools") for name in ARMS}
    if dist["previous"] != old["distribution"]["improved"] or (root / "revision").read_text().strip() != REVISION:
        raise ValueError("Wrong deployment")
    parity = read_json(root / "improved/parity.json")
    if not parity["live"]["cloning"]["canCreateDatabase"] or "cohesive-publication-test" not in parity["examples"]["ElasticPublicationFixture"]["content"]:
        raise ValueError("Missing cloning or template discovery")
    if read_json(root / "order.json") != list(schedule()):
        raise ValueError("Schedule drift")
    return dict(protocol, shared=left, overview=digest, distribution=dist, sdk=old["revisions"][1],
                discovery=[old["revisions"][1], REVISION], prompt=sha(root / "standard-prompt.txt"),
                runner=sha(Path(__file__)), headers=sha(HERE / "headers.txt"), tools={k: tools(k) for k in ARMS})


def rows(root, order):
    """Verify each actual dispatch and exposed tools before tabulating independent grades."""
    for slot, item in enumerate(order):
        name = item["condition"]
        folder = root / name
        saved = folder / "frozen" / item["id"]
        if not (saved / "metrics.json").exists():
            continue
        dispatch = read_json(saved / "dispatch.json")
        if dispatch["packet"] != (root / "standard-prompt.txt").read_text():
            raise ValueError("Changed prompt")
        if (dispatch["tokens"], dispatch["tokenPolicy"], dispatch["model"]) != (BUDGET.limit, BUDGET.name, MODEL):
            raise ValueError("Changed policy")
        if sorted(read_json(saved / "session.json")["tools"]["cohesive"]) != tools(name):
            raise ValueError("Unexpected MCP exposure")
        yield dict(condition=name, **audit(folder, slot, item))


def launch(slot):
    """Run one isolated process, refusing to overwrite incomplete author evidence."""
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
        prepare(root, Path(sys.argv[4]))
        record(root / "pins.json", pins(root, binary))
    elif mode == "report":
        report(root, HERE, campaign=sys.modules[__name__], adoption=adoption)
    elif mode == "replay":
        run_replays(root, sys.argv[4:], sys.modules[__name__])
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
            fixed["tools"] = tools(item["condition"])
            run_trial(root / item["condition"], binary, slot, item, fixed, BUDGET, runtime=True, performance=True)
        else:
            raise ValueError("Unknown campaign mode")
