"""Check every logical command against expected G0 behavior and durable PostgreSQL rows."""
from collections import defaultdict


def require(condition, detail):
    """Reject a broken observation even when Python assertions are disabled."""
    if not condition:
        raise ValueError(detail)


def indexed(rows, field):
    """Index observed rows, refusing duplicate identifiers."""
    result = {row[field]: row for row in rows}
    require(len(rows) == len(result), f"duplicate {field}")
    return result


def check(trial, data):
    """Reconstruct expected keys, effects and stock history independently of the runtime."""
    workers, keys = trial["workers"], trial["keys"]
    initial = trial["warmup"] + trial["count"] + 100
    receipts = indexed(data["receipts"], "instance")
    entities = indexed(data["entities"], "key")
    require(len(entities) == 6, "unexpected inventory cardinality")
    require(len(receipts) == initial - 100, "receipt count")
    require(data["elapsed_ns"] > 0, "empty clock interval")
    remaining = {f"sku{i}": initial for i in range(6)}
    for prefix, field, total in [("warm", "warm", trial["warmup"]), ("run", "rows", trial["count"])]:
        samples = indexed(data[field], "id")
        require(len(samples) == total, f"{prefix} completion count")
        balances = defaultdict(list)
        for worker in range(workers):
            sku = f"sku{worker % keys}"
            for number in range(total // workers):
                identity = f"{prefix}-{worker}-{number}"
                sample = samples[identity]
                attempts = sample["attempts"]
                require(1 <= attempts <= trial["max_attempts"], f"{identity} attempts")
                if trial["policy"] == "serialized" or workers == keys:
                    require(attempts == 1, f"{identity} unexpected conflict")
                require(sample["latency_ns"] > 0, f"{identity} latency")
                if field == "rows":
                    require(sample["latency_ns"] <= data["elapsed_ns"], f"{identity} outside clock")
                decision = sample["decision"]
                available = decision["after"]["available"]
                balances[sku].append(available)
                expected = dict(
                    applied=True, outcome="Reserved", references={},
                    after=dict(sku=sku, partition="local", available=available),
                    emissions=[dict(type="fulfillment/stock-reserved", revision=1,
                                    payload=dict(sku=sku, quantity=1))],
                )
                require(decision == expected, f"{identity} wrong decision or event")
                receipt = dict(instance=identity, step=-1, root="example/inventory",
                               key=sku, operation="fulfillment/reserve",
                               payload=dict(quantity=1), decision=expected)
                require(receipts[identity] == receipt, f"{identity} receipt mismatch")
        # Winners are nondeterministic. Every integer balance must occur exactly once.
        for sku, values in balances.items():
            start = remaining[sku]
            remaining[sku] -= len(values)
            require(sorted(values) == list(range(remaining[sku], start)), f"{sku} debit history")
    for sku, available in remaining.items():
        row = entities[sku]
        require(row["root"] == "example/inventory", f"{sku} root")
        require(row["version"] == 1 + initial - available, f"{sku} version")
        require(row["body"] == dict(sku=sku, partition="local", available=available),
                f"{sku} final stock")
