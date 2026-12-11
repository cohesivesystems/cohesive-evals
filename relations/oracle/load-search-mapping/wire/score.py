"""Drive any load-search wire executable and emit the six private behavioral verdicts."""

import argparse
import json
import subprocess
from pathlib import Path

from jsonschema import Draft202012Validator


def scenario(loads, customers, equipment):
    """Encode native-independent input tuples in the public wire shape."""
    return {
        "loads": [dict(id=i, customerId=c, equipmentId=e) for i, c, e in loads],
        "customers": [dict(id=i, name=n) for i, n in customers],
        "equipment": [dict(id=i, number=n) for i, n in equipment],
    }


def vectors():
    """Yield check number, operation, inputs and independently specified expectations."""
    mixed = scenario(
        [("freight-z", "account-z", "tractor-z"), ("freight-open", "account-a", None),
         ("freight-a", "account-a", "tractor-a"), ("freight-spare", "account-z", None)],
        [("account-a", "Alpha"), ("account-z", "Zulu")],
        [("tractor-a", "TX-001"), ("tractor-z", "TX-999")],
    )
    rows = [("freight-z", "Zulu", "TX-999"), ("freight-open", "Alpha", None),
            ("freight-a", "Alpha", "TX-001"), ("freight-spare", "Zulu", None)]
    yield 1, "map", scenario([("freight-41", "account-north", "tractor-9")],
        [("account-north", "Northwind")], [("tractor-9", "TX-904")]), [("freight-41", "Northwind", "TX-904")]
    yield 2, "map", scenario([("freight-unassigned", "account-west", None)],
        [("account-west", "Westward")], [("unused-unit", "UNUSED")]), [("freight-unassigned", "Westward", None)]
    yield 3, "map", mixed, rows
    for load, customer, tractor, available, name, number in [
        ("freight-no-account", None, "tractor-3", "account-other", "Other", "TX-303"),
        ("freight-bad-account", "account-missing", "tractor-4", "account-present", "Present", "TX-404"),
    ]:
        yield 4, "map", scenario([(load, customer, tractor)], [(available, name)], [(tractor, number)]), {
            "code": "missing-required-relation", "relationship": "Customer", "referenceId": customer}
    yield 5, "map", scenario([("freight-bad-unit", "account-south", "tractor-missing")],
        [("account-south", "Southern")], [("tractor-present", "TX-101")]), {
            "code": "missing-required-relation", "relationship": "Equipment", "referenceId": "tractor-missing"}
    yield 6, "summarize", mixed, rows


def matches(operation, actual, expected):
    """Check valid domain observations against only the obligations of this scenario."""
    if isinstance(expected, dict):
        return actual == dict(succeeded=False, failure=expected, results=[])
    if not actual["succeeded"] or actual["failure"] is not None or len(actual["results"]) != len(expected):
        return False
    if operation == "summarize":
        return actual["summaries"] == [dict(loadId=i, customerName=c) for i, c, _ in expected]
    return actual["results"] == [dict(loadId=i, customerName=c, equipmentNumber=e) for i, c, e in expected]


def score(command):
    """Return statuses by check ID. Invalid protocol and process failures abort scoring."""
    schema = json.loads(Path(__file__).with_name("schema.json").read_text())
    def validator(name):
        """Select one envelope while retaining local schema references."""
        return Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/" + name})

    statuses = {}
    for index, (number, operation, inputs, expected) in enumerate(vectors()):
        key = f"LSM-BHV-{number:03}"
        request = dict(version=1, task="make-equipment-optional@1", id=str(index), operation=operation, input=inputs)
        validator("request").validate(request)
        result = subprocess.run(command, input=json.dumps(request), text=True, stdout=subprocess.PIPE,
                                check=True, timeout=30)
        response = json.loads(result.stdout)
        validator(operation + "Response").validate(response)
        if response["id"] != request["id"]:
            raise ValueError("Unmatched wire response ID")
        passed = matches(operation, response["observation"], expected)
        if not passed or key not in statuses:
            statuses[key] = "passed" if passed else "failed"
    return statuses


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    arguments = parser.parse_args()
    if not arguments.command:
        parser.error("supply a binding executable and its arguments")
    print(json.dumps(score(arguments.command), indent=2))
