"""Time offline ./check invocations separately from enclosing shell commands.

The participant can write to its own temporary storage. These observations
describe author activity only. Always grade a sealed copy independently.
"""
from pathlib import Path
import re
import shlex
import subprocess

LIMIT = 64 * 1024
HEADER = b"#!/bin/sh\n"
HOOK = b". /tools/check-clock\n"
# This hook runs only in the two plain sh launchers used by the warehouse.
# A single short append per event keeps concurrent invocations distinguishable.
# Leave stdout, stderr and the original shell exit status alone.
CLOCK = r"""_check_stamp() {
    _check_now=$(/bin/date +%s%3N) || return 0
    read -r _check_up _check_idle < /proc/uptime || return 0
    printf '%s %s %s %s %s\n' "$1" "$$" "$_check_now" "$_check_up" "$2" >> /run/check-clock/events || :
}
if [ "${0##*/}" = check ]; then
    _check_stamp start - 2>/dev/null
    trap '_check_stamp end "$?" 2>/dev/null' 0
fi
"""
LINE = re.compile(rb"(start|end) ([1-9][0-9]{0,9}) ([0-9]{13}) ([0-9]{1,12})\.([0-9]{2}) (-|[0-9]{1,3})")


def overlay(check: Path, directory: Path):
    """Stage read-only mounts for a frozen, trap-free sh launcher, leaving the answer tree intact."""
    if check.is_symlink() or not check.is_file() or not check.stat().st_mode & 0o111:
        raise ValueError("Expected the original executable check file")
    original = check.read_bytes()
    if not original.startswith(HEADER) or re.search(rb"\b(?:trap|exec)\b", original):
        raise ValueError("Expected a simple /bin/sh launcher without exec or exit traps")
    directory.mkdir(mode=0o700)
    entry = directory / "check"
    entry.write_bytes(HEADER + HOOK + original[len(HEADER):])
    entry.chmod(0o555)
    clock = directory / "check-clock"
    clock.write_text(CLOCK)
    clock.chmod(0o444)
    return [
        "-v", f"{entry.resolve()}:/work/check:ro",
        "-v", f"{clock.resolve()}:/tools/check-clock:ro",
        "--tmpfs", "/run/check-clock:rw,noexec,nosuid,nodev,uid=1654,gid=1654,mode=700,size=1m",
    ]


def collect(host):
    """Read a bounded trace from the running sandbox before teardown. Never read participant paths on the host."""
    probe = """
    log=/run/check-clock/events
    test -d /run/check-clock && test ! -L "$log" || exit 1
    if test -e "$log"; then
        test -f "$log" || exit 1
        /usr/bin/head -c "$1" "$log"
    fi
    """
    return subprocess.check_output(
        ["docker", "exec", host, "/bin/sh", "-ec", probe, "sh", str(LIMIT + 1)], timeout=10
    )


def parse(raw):
    """Pair starts with exits by shell PID. Reject truncation, orphan events and inconsistent clocks."""
    if len(raw) > LIMIT or (raw and not raw.endswith(b"\n")):
        raise ValueError("Incomplete check trace")
    active = {}
    samples = []
    for line in raw.splitlines():
        match = LINE.fullmatch(line)
        if not match:
            raise ValueError("Malformed check event")
        kind, pid, stamp, seconds, hundredths, code = match.groups()
        wall = int(stamp)
        monotonic = int(seconds) * 1000 + int(hundredths) * 10
        if kind == b"start":
            if pid in active or code != b"-":
                raise ValueError("Invalid check start")
            active[pid] = wall, monotonic
            continue
        if pid not in active or code == b"-" or int(code) > 255:
            raise ValueError("Invalid check exit")
        start, previous = active.pop(pid)
        elapsed = wall - start
        # Linux reports uptime in hundredths of a second. Allow some scheduling
        # delay between the two samples but do not silently accept a clock step.
        if elapsed < 0 or monotonic < previous or abs(elapsed - (monotonic - previous)) > 250:
            raise ValueError("Inconsistent check clocks")
        samples.append(dict(startedAtMs=start, completedAtMs=wall, durationMs=elapsed, exitCode=int(code)))
    # SIGKILL cannot run an exit trap. Keep interrupted starts visible without
    # crediting them with the status or duration of the enclosing command.
    for start, _ in active.values():
        samples.append(dict(startedAtMs=start, completedAtMs=None, durationMs=None, exitCode=None))
    return sorted(samples, key=lambda entry: entry["startedAtMs"])


def check_launcher(command):
    """Recognize a literal check in command position as corroboration for an observed exit."""
    if not isinstance(command, str) or "/check" not in command:
        return False
    try:
        words = shlex.split(command)
    except ValueError:
        return False
    if len(words) == 3 and words[1] in ("-c", "-lc"):
        command = words[2]
    # This is deliberately a narrow signal, never evidence that a process ran.
    # Accept simple env assignments, shell interpreters and command separators.
    return bool(re.search(
        r"(?:^|[\n;&|(])[ \t]*(?:[a-zA-Z_]\w*=[^\s;&|]+[ \t]+)*"
        r"(?:(?:sh|bash)[ \t]+)?(?:\./|/work/)check(?=$|[\s;&|)<>])", command
    ))


def correlate(samples, commands):
    """Find a unique enclosing command for each complete invocation, using only observed clocks.

    Inputs are parsed samples and completed commandExecution items, in controller order.
    Indices are one-based. Keep strict containment and exit-only attribution distinct.
    Missing or ambiguous evidence cannot supply an exit-only association.
    """
    intervals = []
    launchers = set()
    for index, item in enumerate(commands, start=1):
        start = item.get("startedAtMs")
        end = item.get("completedAtMs")
        if type(start) is int and type(end) is int and start <= end:
            intervals.append((index, start, end))
            if check_launcher(item.get("command")):
                launchers.add(index)
    result = []
    for sample in samples:
        first = sample["startedAtMs"]
        last = sample["completedAtMs"]
        matches = [index for index, start, end in intervals
                   if last is not None and start <= first <= last <= end]
        # The controller can announce a command after the child has started.
        # Never widen an interval or fill in a missing exit from the outer shell.
        exit_match = None
        if not matches and last is not None and first < last:
            active = [index for index, start, end in intervals if start <= last <= end]
            if len(active) == 1 and active[0] in launchers:
                exit_match = active[0]
        result.append(dict(sample, commandIndex=matches[0] if len(matches) == 1 else None,
                           exitCommandIndex=exit_match))
    return result
