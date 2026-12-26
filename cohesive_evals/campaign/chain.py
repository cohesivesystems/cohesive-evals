"""Run the registered cumulative paths without changing historical evolution scores."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from ..evidence import sha
from ..evolution import assess, count, index_graph, read, score
from ..harness.sandbox import files


PATHS = {
    "warehouse": ("baseline", "partial-release", "remainder", "ranked", "historical", "search-cutover"),
    "loads": ("baseline", "partial-delivery"),
}
PARTS = {"application", "locks", "migrations", "database", "pending"}
INVALID = {"setup", "unsupported", "infrastructure", "protocol"}


def fingerprint(value):
    """Identify structured evidence independent of JSON indentation and key order."""
    data = json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return sha256(data.encode()).hexdigest()


def inventory(root: Path):
    """Hash the exact file inventory, rejecting linked or special participant inputs."""
    if root.is_symlink() or not root.is_dir():
        raise ValueError(f"Expected an ordinary directory at {root}")
    for item in root.rglob("*"):
        if (item.is_symlink() or not (item.is_dir() or item.is_file())
                or (item.is_file() and item.stat().st_nlink != 1)):
            raise ValueError(f"Unexpected link or special file at {item}")
    return files(root)


def checkpoint(root: Path):
    """Bind the five handoff parts. An empty queue needs an explicit exported inventory."""
    manifest = inventory(root)
    if {Path(path).parts[0] for path in manifest} != PARTS or any(
        not (root / part).is_dir() for part in PARTS
    ):
        raise ValueError("Incomplete checkpoint or unregistered files")
    return fingerprint(manifest)


def label(value, field):
    """Reject ambiguous labels rather than recording a padded identity as a new arm or model."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing {field}")
    if value != value.strip():
        raise ValueError(f"Whitespace around {field}")
    return value


def digest(value):
    """Reject malformed SHA-256 records, including placeholders in missing evidence."""
    if (not isinstance(value, str) or len(value) != 64
            or any(c not in "0123456789abcdef" for c in value)):
        raise ValueError("Expected a SHA-256 digest")
    return value


def path_for(track, graph):
    """Allow only the registered linear prefix, even if later tasks exist in the graph."""
    if track not in PATHS:
        raise ValueError("Unknown campaign track")
    path = PATHS[track]
    tasks = {task["id"]: task for task in graph["tasks"]}
    for i, task in enumerate(path):
        parent = None if i == 0 else path[i - 1]
        if task not in tasks or tasks[task]["parent"] != parent:
            raise ValueError(f"Unexpected parent for {task}")
    return path


def history(graph, steps):
    """Use the historical scorer for credit, including a qualified baseline alone."""
    if len(steps) != 1:
        return score(graph, {"steps": steps})
    baseline = steps[0]
    if baseline["status"] != "observed":
        raise ValueError("Missing passing baseline")
    checks = index_graph(graph)["baseline"]
    result = assess(checks, checks, baseline["outcomes"], {}, {})
    if not result["strict"]:
        raise ValueError("Baseline failed")
    return [dict(task="baseline", depth=0, status="observed", **result)]


def summary(graph_path, run):
    """Validate a sealed prefix and derive the only next request allowed by its history."""
    graph = read(graph_path)
    if sha(graph_path) != run["graphSha256"]:
        raise ValueError("Graph changed after registration")
    path = path_for(run["track"], graph)
    label(run["run"], "run")
    label(run["condition"], "condition")
    steps = run["steps"]
    if type(run["version"]) is not int or run["version"] != 1 or not isinstance(steps, list) or not steps:
        raise ValueError("Expected a versioned, nonempty trajectory")
    previous = None
    terminal = None
    for depth, step in enumerate(steps):
        if terminal or depth >= len(path) or step["task"] != path[depth]:
            raise ValueError("Stopped, out of sequence or outside the registered path")
        if step.get("input") != previous:
            raise ValueError(f"Replaced checkpoint at {step['task']}")
        if type(step.get("capped", False)) is not bool:
            raise ValueError("Expected a Boolean budget stop")
        if step["status"] == "observed":
            previous = digest(step["output"])
        else:
            if "output" in step:
                raise ValueError("A stopped attempt cannot supply a continuation")
            terminal = step["status"]

    rows = history(graph, steps)
    unbroken = True
    for row, step in zip(rows, steps, strict=True):
        if row["strict"] is not True:
            unbroken = False
        row["unbroken"] = unbroken
        row["capped"] = step.get("capped", False)
        row["input"] = step.get("input")
        row["output"] = step.get("output")
        if any(k in step for k in ("registration", "treatment", "roles", "slot", "schedule", "attempt")):
            for key in ("registration", "treatment", "roles", "schedule", "slot"):
                row[key] = digest(step[key])
            row["attempt"] = label(step["attempt"], "attempt")
    if len({"registration" in row for row in rows[1:]}) > 1:
        raise ValueError("A registered path requires a receipt for each change")
    if any("registration" in row for row in rows[1:]):
        label(run.get("lineage"), "starter lineage")
    remaining = list(path[len(rows):])
    return dict(version=1, run=run["run"], condition=run["condition"], track=run["track"],
                lineage=run.get("lineage"),
                graphSha256=run["graphSha256"], trajectorySha256=fingerprint(run),
                steps=rows, stop=terminal, blocked=remaining if terminal else [],
                next=remaining[0] if remaining and not terminal else None)


def advance(graph_path, run, inherited, execute):
    """Check the actual restore payload before revealing a task. Return a new validated prefix.

    The trusted executor restores the bundle, runs one stage and returns its independent
    observation and optional output directory. A build, startup or setup stop has no bundle.
    """
    prefix = summary(graph_path, run)
    task = prefix["next"]
    if task is None:
        raise ValueError("No eligible successor")
    received = checkpoint(inherited)
    if received != prefix["steps"][-1]["output"]:
        raise ValueError("Restore bytes do not match the previous submission")
    observation, successor = execute(task, inherited)
    if observation["task"] != task or {"input", "output"} & observation.keys():
        raise ValueError("Invalid executor receipt")
    step = dict(observation, input=received)
    if successor is not None:
        step["output"] = checkpoint(successor)
    updated = dict(run, steps=[*run["steps"], step])
    summary(graph_path, updated)
    return updated


def dispatch(graph_path, run, inherited, manifest, expected, packet, delivery, execute, *,
             panel_path, repo, schedule, ticket):
    """Apply the preregistered environment and checkpoint gates before one authoring step."""
    from .admission import admit, treatment
    from .panel import check_attempt, check_release

    admit(manifest, expected, packet, delivery)
    plan = manifest["plan"]
    prefix = summary(graph_path, run)
    if (plan["lineage"] != prefix["lineage"] or plan["track"] != prefix["track"]
            or plan["condition"] != prefix["condition"] or plan["stage"] != prefix["next"]
            or plan["pins"]["graph"] != prefix["graphSha256"]
            or plan["pins"]["parent"] != prefix["steps"][-1]["output"]):
        raise ValueError("Registration does not match this graph, condition, task and parent")
    if any(row.get("roles") != plan["pins"]["roles"] for row in prefix["steps"][1:]):
        raise ValueError("Earlier step lacks the registered interaction mapping")
    roles = read(graph_path.with_name("interaction-roles-v1.json"))
    if fingerprint(roles) != plan["pins"]["roles"] or roles["graphSha256"] != prefix["graphSha256"]:
        raise ValueError("Changed interaction mapping at launch")
    check_release(manifest, panel_path, repo)
    check_attempt(schedule, ticket, manifest, delivery)
    # A valid prior dump alone cannot attest to the code in the author's workspace.
    # Preserve original paths under both parts so a restored file cannot be renamed away.
    for role, part in (("starter", "application"), ("lock", "locks")):
        staged = {k: v["sha256"] for k, v in manifest["artifacts"].items() if v["role"] == role}
        if staged != inventory(inherited / part):
            raise ValueError(f"Replaced inherited {part}")

    def observed(task, root):
        """Bind the controller receipt to the admitted bytes before scoring the successor."""
        step, output = execute(task, root)
        return dict(step, registration=expected, treatment=treatment(manifest),
                    schedule=ticket["schedule"], slot=ticket["slot"], attempt=ticket["attempt"],
                    roles=plan["pins"]["roles"]), output

    return advance(graph_path, run, inherited, observed)


def by_depth(graph_path, trajectories):
    """Count attrition from the fixed starting cohort, preserving missing and masked outcomes."""
    runs = [summary(graph_path, trajectory) for trajectory in trajectories]
    if not runs or len({run["run"] for run in runs}) != len(runs):
        raise ValueError("Expected unique trajectories")
    first = runs[0]
    if any(run["track"] != first["track"] or run["condition"] != first["condition"] for run in runs):
        raise ValueError("Keep each track and treatment separate")
    results = []
    for depth, task in enumerate(PATHS[first["track"]]):
        rows = [run["steps"][depth] for run in runs if len(run["steps"]) > depth]
        if len({row.get("treatment") for row in rows}) > 1:
            raise ValueError(f"Separate treatments at {task}")
        blocked = sum(task in run["blocked"] for run in runs)
        observed = [row for row in rows if row["status"] == "observed"]
        valid = [row for row in rows if row["strict"] is not None]
        known_broken = sum(any(s["strict"] is False for s in r["steps"][:depth+1]) for r in runs)
        surviving = sum(row["unbroken"] for row in rows)
        changes = Counter(c for row in observed for c in row["changes"].values())
        results.append(dict(
            task=task, treatment=rows[0].get("treatment") if rows else None,
            starters=len(runs), reached=len(rows), observed=len(observed),
            blocked=blocked, pending=len(runs) - len(rows) - blocked,
            strict=count(sum(row["strict"] for row in valid), len(valid)),
            unbroken=surviving, broken=known_broken, unknown=len(runs) - surviving - known_broken,
            recovered=sum(row["strict"] and not row["unbroken"] for row in observed),
            stops=dict(Counter(row["status"] for row in rows if row["status"] != "observed")),
            unscored=sum(row["status"] in INVALID for row in rows),
            capped=sum(row["capped"] for row in rows), changes=dict(changes),
            regressions=sum(len(row["regressions"]) for row in observed),
            preserved=count(sum(row["preserved"]["passed"] for row in observed),
                            sum(row["preserved"]["total"] for row in observed)),
            credit=count(sum(row["prerequisiteAware"]["passed"] for row in observed),
                         sum(row["prerequisiteAware"]["total"] for row in observed)),
        ))
    return results
