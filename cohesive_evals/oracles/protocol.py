"""Validate a JSON transition exchange before the evaluator compares it to application behavior."""

from dataclasses import asdict
import json
import subprocess

from . import release, remainder

VERSION = 1
STATES = {"partial-release": release.Order, "remainder": remainder.Ledger}
QUANTIFIED = {"ship", "release-quantity"}
COMMANDS = {
    "partial-release": QUANTIFIED | {"hold", "release", "pack", "unpack"},
    "remainder": {"ship", "cancel", "restart"},
}


class OracleError(RuntimeError):
    """Report an evaluator setup failure, never an unmet participant obligation."""


def _unique(pairs):
    """Reject duplicate keys rather than silently choosing a conflicting value."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise OracleError(f"Duplicate oracle field: {key}")
        result[key] = value
    return result


def decode(payload):
    """Decode one UTF-8 JSON document, rejecting malformed and trailing data."""
    try:
        return json.loads(payload.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError) as error:
        raise OracleError("Invalid oracle JSON") from error


def _envelope(message, keys):
    """Check the exact v1 envelope. JSON booleans are not version integers."""
    if not isinstance(message, dict) or message.keys() != keys:
        raise OracleError("Unexpected oracle fields")
    if type(message["version"]) is not int or message["version"] != VERSION:
        raise OracleError("Unsupported oracle version")


def _state(task, raw):
    """Check exact state shape and scalar types before constructing a reference value."""
    model = STATES[task]
    template = asdict(model())
    if not isinstance(raw, dict) or raw.keys() != template.keys():
        raise OracleError(f"Invalid {task} state fields")
    for key, value in raw.items():
        if type(value) is not type(template[key]) or (type(value) is int and value < 0):
            raise OracleError(f"Invalid {task} state field: {key}")
    if task == "partial-release" and raw["status"] not in {"Submitted", "Packed", "Shipped"}:
        raise OracleError("Unknown order status")
    return model(**raw)


def _validate(request):
    """Resolve a supported task, state and command before calling either backend."""
    _envelope(request, {"version", "task", "state", "command", "quantity"})
    task, command, quantity = request["task"], request["command"], request["quantity"]
    if not isinstance(task, str) or task not in STATES:
        raise OracleError("Unknown oracle task")
    if not isinstance(command, str) or command not in COMMANDS[task]:
        raise OracleError("Unknown oracle command")
    if task == "partial-release" and command in QUANTIFIED:
        if type(quantity) is not int or not -(2**31) <= quantity < 2**31:
            raise OracleError("Expected an Int32 quantity")
    elif quantity is not None:
        raise OracleError("Unexpected quantity")
    return _state(task, request["state"])


def python_reply(request):
    """Evaluate a wire request using the same independent Python rules as the original pilots."""
    before = _validate(request)
    if request["task"] == "partial-release":
        status, after = release.step(before, request["command"], request["quantity"])
    else:
        status, after = remainder.apply(before, request["command"])
    return dict(version=VERSION, status=status, state=asdict(after))


def _external(argv, request, timeout):
    """Run a trusted evaluator executable with one document over stdin and a bounded deadline."""
    try:
        result = subprocess.run(argv, input=json.dumps(request).encode() + b"\n",
                                capture_output=True, timeout=timeout, check=True)
    except (OSError, subprocess.SubprocessError) as error:
        raise OracleError(f"Oracle process failed: {error}") from error
    return decode(result.stdout)


def transition(task, before, command, quantity=None, *, executable=None, timeout=10):
    """Get expected status and typed state, using in-process Python unless an argv is supplied."""
    request = dict(version=VERSION, task=task, state=asdict(before), command=command, quantity=quantity)
    if executable is None:
        reply = python_reply(request)
    else:
        _validate(request)
        if not isinstance(executable, (list, tuple)) or not executable:
            raise OracleError("Expected a nonempty oracle argument list")
        reply = _external(executable, request, timeout)
    _envelope(reply, {"version", "status", "state"})
    status = reply["status"]
    if command == "restart":
        if status is not None:
            raise OracleError("Restart has no HTTP status")
    elif type(status) is not int or status not in ({200, 400, 409} if task == "partial-release" else {200, 409}):
        raise OracleError("Invalid oracle status")
    return status, _state(task, reply["state"])
