"""Grade only sealed application files in a fresh container without access to the oracle."""
import argparse
from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import time

from author import ARMS, TRACK, empty_database, environment, image, sandbox, schedule, source
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.evolution import index_graph, score
from cohesive_evals.errors import AdapterError
from histories import cases, number, RESTART
from oracle import Oracle
from qualify import canonical, GRAPH, worker

TASK = "partial-delivery"
PATHS = index_graph(GRAPH)


def schedules():
    """Exercise the qualified cases and a second instance with changed keys, time and units."""
    for label, history in cases(True):
        yield label, list(number(history))
        changed = []
        for command in number(history):
            if "load" in command:
                command["load"] = "load-" + command["load"]
                command["id"] = "request-" + command["id"]
            if "units" in command:
                command["units"] *= 3
            if "start" in command:
                command["start"] -= 317
                command["end"] -= 317
            if "vehicle" in command:
                command["vehicle"] = "W" if command["vehicle"] == "V" else "V"
            changed.append(command)
        yield label, changed


def equal(left, right):
    """Keep booleans and numbers distinct while ignoring object key order."""
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def history_results(connect):
    """Observe every named history, retaining first divergence and unreachable setups."""
    issues = {}
    with ExitStack() as stack:
        send = stack.enter_context(connect())
        for index, (label, history) in enumerate(schedules()):
            model = Oracle()
            if send({"op": "Reset"}) != {"result": "OK"}:
                raise AdapterError("protocol", "Reset failed")
            for step, request in enumerate(history):
                wrong = []
                if request == RESTART:
                    stack.close()
                    send = stack.enter_context(connect())
                else:
                    expected = model.apply(request)
                    reply = send(request)
                    if (label in {"recovery.dispatch", "interaction.recovery"}
                            and history[step+1:step+2] == [RESTART]):
                        continue
                    if not equal(expected, reply):
                        wrong.append("reply")
                actual = canonical(send({"op": "Observe"}))
                for key, value in model.observe().items():
                    if not equal(actual[key], value):
                        wrong.append(key)
                if wrong:
                    issues.setdefault(label, []).append(dict(case=index, step=step, op=request["op"],
                                                            failed=wrong))
                    break
    return issues


def outcomes(issues):
    """Mask repeated failure of the prerequisite setup only when it blocks the probe."""
    result = dict.fromkeys(PATHS[TASK], "pass")
    # Only exact reproduced prerequisite failures can mask a downstream observation.
    # A successful partial receipt followed by a later mismatch is still a failure.
    schedules_by_id = list(schedules())
    for label in PATHS[TASK]:
        if label not in issues:
            continue
        result[label] = "fail"
        missing = [p for p in PATHS[TASK][label] if result[p] != "pass"]
        def blocked(witness):
            """Match the same failed setup operation and fields on the same input variant."""
            index = witness["case"]
            prefix = schedules_by_id[index][1][:witness["step"]+1]
            for parent in missing:
                for earlier in issues[parent]:
                    if (prefix == schedules_by_id[earlier["case"]][1][:earlier["step"]+1]
                            and earlier["failed"] == witness["failed"]
                            and witness["step"] + 1 < len(schedules_by_id[index][1])):
                        return True
            return False
        if all(blocked(w) for w in issues[label]):
            result[label] = "masked"
    return result


@contextmanager
def host(packet, arm):
    """Copy only the trusted packet and one submission into isolated temporary storage."""
    name = "lifecycle-grade-" + secrets.token_hex(6)
    launch = sandbox.participant_command(name, packet, image(arm), False, environment())
    subprocess.run([*launch, "sleep", "infinity"], check=True, stdout=-1)
    try:
        subprocess.run(["docker", "exec", name, "mkdir", "/tmp/work"], check=True)
        sandbox.command(name, "cp", "-R", "/work/.", ".")
        yield name
    finally:
        subprocess.run(["docker", "rm", "-f", name], check=True, stdout=-1)


@contextmanager
def started(name):
    """Run the fixed foreground host and kill it before cold restart, preserving only Postgres."""
    launch = ["docker", "exec", "-i", "-w", "/tmp/work", name, "sh", "-c",
              "echo $$ >/tmp/ll.pid; exec ./run"]
    with worker(TRACK, launch, os.environ) as send:
        try:
            yield send
        finally:
            sandbox.command(name, "sh", "-c", 'kill -9 "$(cat /tmp/ll.pid)"', check=False)


def grade(root, arm, submission):
    """Separate compilation and execution failures from observed behavioral verdicts."""
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        packet = Path(tmp) / "packet"
        shutil.copytree(root / arm, packet)
        if sandbox.files(packet) != read_json(root / "manifest.json")["starters"][arm]:
            raise ValueError("Starter drift")
        shutil.copyfile(submission, packet / source(arm))
        with host(packet, arm) as name:
            build = sandbox.command(name, "./check", check=False)
            if build.returncode:
                (submission.parent / (submission.name + ".build.log")).write_text(build.stdout + build.stderr)
                return dict(status="build")
            with empty_database(name):
                issues = history_results(lambda: started(name))
    baseline = dict(task="baseline", status="observed", outcomes=dict.fromkeys(PATHS["baseline"], "pass"))
    current = dict(task=TASK, status="observed", outcomes=outcomes(issues))
    return dict(status="observed", evidence=issues, score=score(GRAPH, {"steps": [baseline, current]})[-1])


def verify(root, qualified):
    """Check each known solution and exercise qualification of failures and masked checks."""
    for arm in ARMS:
        ref = qualified / (arm.lower().replace("-", "_") + "1") / source(arm)
        result = grade(root, arm, ref)
        if result["status"] != "observed" or not result["score"]["strict"]:
            raise ValueError((arm, result))
        print(arm, "qualified", flush=True)
    for label in ("receipt.partial", "interaction.release"):
        path = qualified / ("fault_" + label.replace(".", "_")) / "Application.cs"
        result = grade(root, "Conventional", path)
        verdict = result["score"]["raw"]
        if verdict[label] != "fail":
            raise ValueError(result)
        if label == "receipt.partial" and verdict["interaction.capacity"] != "masked":
            raise ValueError(result)
        print(label, "detected", flush=True)


def collect(root):
    """Grade each distinct checkpoint once per slot, binding reused scores to identical bytes."""
    for block in schedule():
        for slot in block:
            folder = root / slot
            if (folder / "scores.json").exists():
                continue
            if not (folder / "final").is_file():
                return
            scored = {}
            for key in ("draft", "final"):
                path = folder / key
                if not path.is_file():
                    scored[key] = dict(status="missing")
                    continue
                digest = sha(path)
                if key == "final" and digest == scored["draft"].get("sha"):
                    scored[key] = dict(scored["draft"], identical=True)
                else:
                    scored[key] = dict(grade(root, slot.split("-", 1)[1], path), sha=digest)
                print(slot, key, scored[key]["status"], flush=True)
            dump(folder / "scores.json", scored)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.verify:
        verify(args.root, args.verify)
    else:
        collect(args.root)
