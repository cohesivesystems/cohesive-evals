"""Independently score the fixed reader scenario and source citations, without model grading."""
import re

PREDICTIONS = {
    "visits": [["a", "Dock"], ["b", None], ["c", "Dock"]],
    "arrival": ["A"],
    "rename": ["A", "B"],
    "typeChange": ["A", "C"],
    "move": ["B", "C"],
}
PATHS = {
    "typePath": ["Load.EquipmentId", "Equipment.TypeId"],
    "facilityPath": ["Stop.FacilityId"],
}


def cites(lines, number, key):
    """Require an original source line using the requested key outside declarations."""
    if type(number) is not int or not 1 <= number <= len(lines):
        return False
    line = lines[number - 1].strip()
    if line.startswith(("type ", "export type ", "//", "/*")) or "type_id?:" in line:
        return False
    return bool(re.search(rf"\b{key}_?id\b", line, re.IGNORECASE))


def score(arm, source, answer):
    """Compare pre-edit predictions, dependency paths, implementation strategy and two citations."""
    lines = source.splitlines()
    expected = "sdk" if arm in ("parent", "candidate") else "sql"
    fields = set(PREDICTIONS) | set(PATHS) | {"reverse", "typeLine", "facilityLine"}
    return dict(
        exactKeys=set(answer) == fields,
        predictions={key: answer.get(key) == value for key, value in PREDICTIONS.items()},
        dependencies={**{key: answer.get(key) == value for key, value in PATHS.items()},
                      "reverse": answer.get("reverse") == expected},
        citations={"typeLine": cites(lines, answer.get("typeLine"), "type"),
                   "facilityLine": cites(lines, answer.get("facilityLine"), "facility")})
