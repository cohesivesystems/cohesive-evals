"""Visible checks shared by the starter and its requested change."""

import argparse
import json
import runpy


def stock_defaults(tests):
    """Use this packet's public inventory defaults for earlier inventory checks."""
    fields = json.loads((tests.parent / "seed.schema.json").read_text())["$defs"]["Inventory"]
    return {name: spec["default"] for name, spec in fields["properties"].items() if "default" in spec}


def suites(tests, inherited):
    """Load the earlier public examples and, unless explicitly skipped, the new ones."""
    paths = sorted(tests.glob("e[0-9]_checks.py"))
    if not inherited:
        example, = tests.glob("*_examples.py")
        paths.append(example)
        paths.extend(sorted(tests.glob("e[0-9]_interaction.py")))
    return [runpy.run_path(str(path)) for path in paths]


def check_response(label, status, value, expected, order_defaults, inventory_defaults):
    """Match the required conflict code or the entire closed, typed success/error body."""
    if status == 409:
        assert isinstance(value, dict) and value.get("code") == expected["code"], (label, value)
        return
    if status == 200 and isinstance(expected, dict):
        if "sku" in expected and "available" in expected:
            expected = {**inventory_defaults, **expected}
        if "id" in expected and "status" in expected:
            expected = {**order_defaults, **expected}
    # Python's ordinary value equality treats False and 0 as equal.
    assert json.dumps(value, sort_keys=True) == json.dumps(expected, sort_keys=True), (label, value, expected)


def arguments():
    """Require an explicit seed or URL and reject optimized runs that skip assertions."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inherited", action="store_true", help="exercise the unedited starter")
    parser.add_argument("--seed", action="store_true", help="print the fresh setup input")
    parser.add_argument("url", nargs="?")
    args = parser.parse_args()
    if not __debug__ or args.seed == bool(args.url):
        parser.error("Use Python without -O and supply either --seed or a host URL")
    return args


def run(args, client, seed, exercise, modules):
    """Print the combined public seed or observations on one freshly seeded host."""
    if args.seed:
        for module in modules:
            for key, values in module["SEED"].items():
                seed.setdefault(key, []).extend(values)
        print(json.dumps(seed))
    else:
        results = exercise(args.url)
        for module in modules:
            results.extend(module["exercise"](client, args.url))
        print(json.dumps(results))

def standalone(seed, exercise):
    """Run the selected example alone on its own freshly seeded host."""
    from contract_tests import Client

    args = arguments()
    if args.inherited:
        raise SystemExit("Use contract_tests.py for inherited checks")
    print(json.dumps(seed if args.seed else exercise(Client, args.url)))
