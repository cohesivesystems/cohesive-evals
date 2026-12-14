"""Inventory development evidence separately from prospective evolution scores."""

import gzip
import json
from statistics import median

from .evidence import sha
from .evolution import index_graph, read

ARMS = ("conventional", "cohesive", "cohesive-mcp")


def session_row(root, task, arm):
    """Check one dispatch against its retained inputs and usage, keeping regrades explicit."""
    name = task["id"]
    request = root / task["request"]
    folder = request.parent / "evidence"
    if name == "partial-release":
        session = folder / "partial-release-01" / arm
        baseline = json.loads((folder / "inherited/report.json").read_bytes())["conditions"][arm]
        database = folder / "inherited" / baseline["snapshot"]
        source = json.loads((folder / "inputs.json").read_bytes())[arm]
        packet = request.read_text()
    else:
        checkpoint = folder / arm
        session = checkpoint / "session"
        manifest = json.loads((checkpoint / "checkpoint.json").read_bytes())
        database = checkpoint / "database.dump"
        source = manifest["source"]
        packet = request.read_text().replace("{reservedOrderId}", manifest.get("reservedOrderId", ""))
    dispatch = json.loads((session / "dispatch.json").read_bytes())
    summary = json.loads((session / "session.json").read_bytes())
    if (dispatch["source"] != source or dispatch["databaseSha256"] != sha(database)
            or dispatch["arm"] != arm or not dispatch["packet"].startswith(packet)):
        raise ValueError(f"Checkpoint or request mismatch at {session}")

    final = json.loads((session / "checkpoint.json").read_bytes())
    if sha(session / "database.dump") != final["databaseSha256"]:
        raise ValueError(f"Final database mismatch at {session}")
    expected = {"cohesive": ["check", "compare", "compatibility", "impact", "inspect", "learn",
                              "references", "resolve", "workspace"]} if arm == "cohesive-mcp" else {}
    if summary["tools"] != expected:
        raise ValueError(f"Unexpected semantic tool exposure at {session}")
    with gzip.open(session / "events.jsonl.gz") as stream:
        events = (json.loads(line) for line in stream)
        usage = [e["params"]["tokenUsage"]["total"] for e in events
                 if e["method"] == "thread/tokenUsage/updated"]
    if not usage or usage[-1] != summary["usage"]:
        raise ValueError(f"Missing or inconsistent usage at {session}")
    if summary["stop"] == "token-budget":
        limit = dispatch["tokens"]
        if usage[-1]["totalTokens"] < limit or any(u["totalTokens"] >= limit for u in usage[:-1]):
            raise ValueError(f"Token stop does not match first crossing at {session}")

    # Only these regrades corrected the evaluator on unchanged submissions.
    original = session / "grade.json"
    grade = original
    if name == "partner-reservation" or (name == "predictive" and arm == "cohesive"):
        grade = session.parent / "qualified-grade.json"
    result = json.loads(grade.read_bytes())
    return {
        "task": name, "arm": arm, "model": dispatch["model"], "controller": dispatch["controller"],
        "stop": summary["stop"], "seconds": summary["elapsedSeconds"], "usage": usage[-1],
        "limit": dispatch["tokens"], "wallLimitSeconds": dispatch["seconds"],
        "emptyPatch": (session / "submission.patch").stat().st_size == 0,
        "dispatchSha256": sha(session / "dispatch.json"),
        "traceSha256": sha(session / "events.jsonl.gz"),
        "patchSha256": sha(session / "submission.patch"),
        "originalKind": json.loads(original.read_bytes())["kind"], "kind": result["kind"],
        "grade": grade.relative_to(root).as_posix(), "gradeSha256": sha(grade),
    }


def inventory(graph_path):
    """Summarize all dispatched arms without treating distinct grader contracts as common scores."""
    graph = read(graph_path)
    index_graph(graph)
    # The v1 request and grader paths are relative to the archived pilot.
    case = graph_path.parent
    if case.name == "sequences":
        case = case.parent
    root = case / "tasks"
    if not root.is_dir():
        root = case / "full-stack"
    rows = []
    assets = {}
    for task in graph["tasks"]:
        assets[task["grader"]] = sha(root / task["grader"])
        if task["parent"] is None:
            continue
        assets[task["request"]] = sha(root / task["request"])
        for arm in ARMS:
            rows.append(session_row(root, task, arm))
    summaries = {}
    for arm in ARMS:
        group = [row for row in rows if row["arm"] == arm]
        if not group:
            raise ValueError("No development sessions")
        summaries[arm] = {
            "sessions": len(group),
            "tokenStops": sum(row["stop"] == "token-budget" for row in group),
            "emptyPatches": sum(row["emptyPatch"] for row in group),
            "medianSeconds": median(row["seconds"] for row in group),
            "medianOutputTokens": median(row["usage"]["outputTokens"] for row in group),
            "cachedInputShare": sum(row["usage"]["cachedInputTokens"] for row in group)
                                / sum(row["usage"]["inputTokens"] for row in group),
        }
    return dict(version=1, scope="development-only", graphSha256=sha(graph_path),
                developmentRevision=graph["developmentRevision"], assetHashes=assets,
                summary=summaries, sessions=rows)
