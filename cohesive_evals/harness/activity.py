"""Summarize visible shell requests without retaining command text or output."""
import re

# Coarse signals, not a shell parser. Mixed commands keep their own bucket.
SIGNALS = {
    "catalog": r"\bcohesive\s+(?:find|learn|examples?|lookup|capabilities)\b",
    "example": r"durable-example",
    "sdk": r"\b(?:docs|packages)/|\.nupkg\b|\.nuget/|\bunzip\b|\bCohesive[.\w-]+\.xml\b",
    "build": r"\bdotnet\s+(?:restore|build|publish)\b",
    "run": r"\bdotnet\s+(?:test|run|\S+\.dll)\b|\b(?:curl|psql)\b",
    "edit": r"\b(?:apply_patch|tee)\b|\bsed\s+-i|(?:^|\s)>{1,2}\s*[^&\s]|\bwrite_text\(",
}
READ = r"\b(?:ls|cat|rg|grep|find|head|tail|sed|wc|less|tree|awk)\b"


def category(command):
    """Identify one likely activity, separating mixed signals and missing commands."""
    if not command:
        return "unknown"
    # Exclude heredoc bodies so embedded sample code does not look like tool invocations.
    line = command.partition("<<")[0].lower()
    matches = [key for key, pattern in SIGNALS.items() if re.search(pattern, line, re.I)]
    if len(matches) > 1:
        return "mixed"
    if matches:
        return matches[0]
    return "inspect" if re.search(READ, line) else "other"


def activity(label, size):
    """Allow only fixed category names and UTF-8 lengths of controller-visible output."""
    if label not in (*SIGNALS, "mixed", "inspect", "other", "unknown"):
        raise ValueError("Invalid command category")
    if size is not None and (type(size) is not int or size < 0):
        raise ValueError("Invalid output length")
    return dict(category=label, outputBytes=size)


def measure(label, output):
    """Measure UTF-8 bytes after controller truncation. Keep missing output distinct from empty output."""
    return activity(label, len(output.encode()) if output is not None else None)
