"""Score one ordered product path from evaluator-owned observations, without loading a candidate."""

from graphlib import TopologicalSorter
import json
from pathlib import Path

from .evidence import sha


def unique(pairs):
    """Reject duplicate JSON keys before they can overwrite a verdict or dependency."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate key: {key}")
        result[key] = value
    return result


def read(path: Path):
    """Load a versioned document, rejecting ambiguous or unsupported inputs."""
    data = json.loads(path.read_bytes(), object_pairs_hook=unique)
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError(f"Expected version 1 in {path}")
    return data


def index_graph(graph):
    """Expand only the active ancestors of each task and sort obligations before dependents."""
    paths = {}
    if not isinstance(graph["tasks"], list):
        raise ValueError("Expected a list of tasks")
    for task in graph["tasks"]:
        name, parent, added = task["id"], task["parent"], task["checks"]
        if not isinstance(name, str) or not name or name in paths:
            raise ValueError(f"Invalid or repeated task: {name}")
        if (not paths and (name != "baseline" or parent is not None)) or (paths and parent not in paths):
            raise ValueError(f"Expected baseline followed by parent-first tasks: {name}")
        previous = paths[parent] if parent else {}
        if not isinstance(added, dict) or not added or previous.keys() & added.keys():
            raise ValueError(f"Expected unique new obligations at {name}")
        active = previous | added
        for key, needs in added.items():
            if not key or not isinstance(needs, list) or any(
                not isinstance(dep, str) or dep not in active for dep in needs
            ) or len(set(needs)) != len(needs):
                raise ValueError(f"Invalid prerequisite list for {name}/{key}")
        paths[name] = {key: active[key] for key in TopologicalSorter(active).static_order()}
    if not paths:
        raise ValueError("Empty graph")
    return paths


def count(passed, total):
    """Expose the denominator, with no implied perfect score on an empty set."""
    return {"passed": passed, "total": total, "rate": passed / total if total else None}


def assess(active, added, raw, previous, last_observed):
    """Keep raw checks separate from transitive credit and track changes in observed behavior."""
    if not isinstance(raw, dict) or raw.keys() != active.keys():
        raise ValueError("Supply exactly one outcome for every active obligation")
    credit = set()
    blocked = {}
    changes = {}
    for key, needs in active.items():
        value = raw[key]
        missing = [dep for dep in needs if dep not in credit]
        if value not in ("pass", "fail", "masked") or (value == "masked" and not missing):
            raise ValueError(f"Invalid outcome or unjustified mask for {key}")
        if missing:
            blocked[key] = missing
        elif value == "pass":
            credit.add(key)
        before = last_observed.get(key)
        if value == "masked":
            changes[key] = "masked"
        elif value == "fail":
            if before is None and key not in added:
                changes[key] = "first-observed-failure"
            else:
                changes[key] = "inherited" if before == "fail" else "originating"
        elif before == "fail":
            changes[key] = "healed"
    passed = {key for key, value in raw.items() if value == "pass"}
    retained = {key for key, value in previous.items() if value == "pass"}
    regressions = sorted(key for key in retained if raw[key] == "fail")
    progress = len(passed & added.keys()) + sum(previous.get(key) == "fail" for key in passed)
    return {
        "raw": raw,
        "strict": len(passed) == len(active),
        "flat": count(len(passed), len(active)),
        "prerequisiteAware": count(len(credit), len(active)),
        "new": count(len(passed & added.keys()), len(added)),
        "newCredited": count(len(credit & added.keys()), len(added)),
        "preserved": count(len(retained & passed), len(retained)),
        "regressions": regressions,
        "progressPrecision": count(progress, progress + len(regressions)),
        "changes": changes,
        "blockedBy": blocked,
    }


def score(graph, trajectory):
    """Require a qualified starting point and a contiguous path; never impute missing checks."""
    paths = index_graph(graph)
    tasks = {task["id"]: task for task in graph["tasks"]}
    rows = []
    previous = {}
    last_observed = {}
    parent = None
    if not isinstance(trajectory["steps"], list):
        raise ValueError("Expected a list of observations")
    for step in trajectory["steps"]:
        name, status = step["task"], step["status"]
        if name not in tasks or tasks[name]["parent"] != parent:
            raise ValueError(f"Unexpected task {name} after {parent}")
        row = {"task": name, "status": status, "depth": len(rows)}
        if status == "observed":
            metrics = assess(paths[name], tasks[name]["checks"], step["outcomes"],
                             previous, last_observed)
            row.update(metrics)
            previous = metrics["raw"]
            last_observed.update({k: v for k, v in previous.items() if v != "masked"})
        elif status in ("build", "startup", "setup", "infrastructure", "unsupported", "protocol"):
            if "outcomes" in step:
                raise ValueError("A non-observation cannot provide behavioral outcomes")
            row["strict"] = False if status in ("build", "startup") else None
            previous = {}
            last_observed.clear()
        else:
            raise ValueError(f"Unknown evaluation status: {status}")
        if not rows and not row["strict"]:
            raise ValueError("The baseline must pass before grading evolution")
        if rows and rows[-1]["strict"] is None:
            raise ValueError("Invalid attempts end the path; retry under a new run ID")
        rows.append(row)
        parent = name
    if len(rows) < 2:
        raise ValueError("Supply a baseline and at least one task")
    return rows


def report(graph_path, input_path):
    """Bind scored rows to the supplied run and exact mapping and observation bytes."""
    trajectory = read(input_path)
    digest = sha(graph_path)
    if trajectory["graphSha256"] != digest:
        raise ValueError("Graph digest mismatch")
    for key in ("run", "condition"):
        if not isinstance(trajectory.get(key), str) or not trajectory[key].strip():
            raise ValueError(f"Missing {key}")
    return dict(version=1, run=trajectory["run"], condition=trajectory["condition"],
                graphSha256=digest, scorerSha256=sha(Path(__file__)), inputSha256=sha(input_path),
                steps=score(read(graph_path), trajectory))
