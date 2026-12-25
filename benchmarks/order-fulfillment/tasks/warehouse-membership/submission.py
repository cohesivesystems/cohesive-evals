"""Freeze private transcripts and reconstruct author source independently of their mutable databases."""
import argparse
from collections import Counter
from pathlib import Path
import shutil

from author_session import tool_digest
from cohesive_evals.harness.budget import GROWTH, Meter, token_update
from cohesive_evals.evidence import dump, read_json, sha, trace_events
from freeze_session import freeze
from participant import files
from warehouse_replay import apply

HERE = Path(__file__).resolve().parent


def reconstruct(root, arm, patch, *, sources=None):
    """Apply just the submitted delta to a new copy of the verified input, never its build outputs."""
    source = root / "inputs" / arm / "work"
    # The first membership cohort shared a native parent. Later tasks carry each arm's own tree.
    pins = read_json(sources or HERE / "pins/sources.json")
    key = arm if sources else arm.removesuffix("-mcp")
    if tool_digest(source) != pins[key]["tree"]:
        raise ValueError("Submission parent does not match the pinned starter")
    target = root / "submitted" / arm
    shutil.copytree(source, target)
    apply(target, patch)
    return target


def metrics(folder):
    """Replay the growth meter and count MCP calls, keeping transcripts and generated credentials private."""
    meter = Meter(GROWTH)
    counts = Counter()
    for event in trace_events(folder / "events.jsonl.gz"):
        update = token_update(event)
        if update:
            meter.update(*update)
        if event.get("method") == "item/completed":
            item = event["params"]["item"]
            if item["type"] == "mcpToolCall":
                counts[item["tool"] + "." + item["status"]] += 1
    session = read_json(folder / "session.json")
    if meter.summary() != session["budget"] or meter.usage != session["usage"]:
        raise ValueError("Reported author usage does not match the frozen trace")
    return dict(stop=session["stop"], elapsedSeconds=session["elapsedSeconds"], budget=meter.summary(),
                usage=meter.usage, growth=meter.charged - meter.usage["outputTokens"], calls=dict(counts),
                hashes={item: sha(folder / item) for item in ("submission.patch", "dispatch.json", "events.jsonl.gz")})


def capture(root, arm, source_only, *, sources=None):
    """Archive before grading and require a byte-exact source round trip, excluding build caches."""
    session = root / "sessions" / arm
    folder = root / "frozen" / arm
    if not source_only and not (session / "checkpoint.json").is_file():
        raise ValueError("Session has not finished shutting down")
    if not source_only:
        dump(session / "grade.json", dict(kind="pending"))
    freeze(root / "inputs" / arm / "work", session, folder, source_only=source_only)
    target = reconstruct(root, arm, folder / "submission.patch", sources=sources)
    expected = {p: digest for p, digest in files(session / "work").items()
                if not {"bin", "obj", "__pycache__"}.intersection(Path(p).parts)}
    if files(target) != expected:
        raise ValueError("Reconstructed submission does not match frozen application files")
    report = dict(metrics(folder), authorCheckpoint=not source_only)
    pins = read_json(root / f"{arm}.json")
    if report["hashes"]["dispatch.json"] != pins["dispatchSha256"][arm]:
        raise ValueError("Captured dispatch does not match the sealed session")
    if "exporterSha256" in pins:
        if tool_digest(root / "template/Development") != pins["exporterSha256"]:
            raise ValueError("Development project changed after dispatch")
        report["exporterSha256"] = pins["exporterSha256"]
    dump(folder / "public.json", report)


def publish_source(root, arm, evidence):
    """Export reviewable diffs without private events. Only blank diff context markers are normalized."""
    frozen = root / "frozen" / arm
    report = read_json(frozen / "public.json")
    patch = frozen / "submission.patch"
    if sha(patch) != report["hashes"]["submission.patch"]:
        raise ValueError("Private patch changed after freezing")
    # Repetitions share the starter and arm name. Never replace an earlier observation.
    evidence.mkdir(parents=True, exist_ok=False)
    public = evidence / "submission.patch"
    public.write_bytes(b"".join(b"\n" if line == b" \n" else line
                                for line in patch.read_bytes().splitlines(keepends=True)))
    dump(evidence / "public.json", dict(report, replaySha256=sha(public),
                                        submittedTree=tool_digest(root / "submitted" / arm)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("arm", choices=("cohesive", "cohesive-mcp", "conventional"))
    parser.add_argument("--sources", type=Path, help="Pinned per-arm parent trees for a continuation")
    parser.add_argument("--evidence", type=Path, help="Separate results directory for replay or export of a repeat")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--replay", action="store_true")
    mode.add_argument("--export-source", action="store_true")
    mode.add_argument("--source-only", action="store_true",
                        help="After author exit, retain code and usage if the final service snapshot failed.")
    args = parser.parse_args()
    if args.evidence and not (args.replay or args.export_source):
        parser.error("--evidence requires --replay or --export-source")
    evidence = args.evidence or HERE / "results" / args.arm
    if args.replay:
        patch = evidence / "submission.patch"
        report = read_json(evidence / "public.json")
        if sha(patch) != report["replaySha256"]:
            raise ValueError("Submission hash mismatch")
        if tool_digest(reconstruct(args.root, args.arm, patch, sources=args.sources)) != report["submittedTree"]:
            raise ValueError("Source differs from the frozen author tree")
    elif args.export_source:
        publish_source(args.root, args.arm, evidence)
    else:
        capture(args.root, args.arm, args.source_only, sources=args.sources)
