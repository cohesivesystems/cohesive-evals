"""Independent Load Lifecycle decisions derived from accepted business history."""

from collections import defaultdict
from copy import deepcopy


class Oracle:
    """Track durable receipts separately from the accepted events used for observations."""

    def __init__(self):
        """Begin a fresh case with the fixture's qualified and unqualified drivers."""
        self.commands = {}
        self.events = defaultdict(list)
        self.qualified = {"D"}

    def load(self, key):
        """Reconstruct one public load, or return None before its creation."""
        stream = self.events.get(key)
        if not stream:
            return None
        creation = stream[0][0]
        assignment = next((c for c, _ in stream if c["op"] == "Assign"), None)
        delivered = sum(delta for _, delta in stream)
        remaining = creation["units"] - delivered
        if remaining == 0:
            status = "Delivered"
        elif any(c["op"] == "Dispatch" for c, _ in stream):
            status = "InTransit"
        else:
            status = "Assigned" if assignment else "Open"
        row = dict(load=key, start=creation["start"], end=creation["end"],
                   units=creation["units"], delivered=delivered, remaining=remaining,
                   status=status, revision=len(stream))
        if assignment:
            row.update(vehicle=assignment["vehicle"], driver=assignment["driver"])
        return row

    def decide(self, request):
        """Return the accepted delivery increment, using None for business rejection."""
        op = request["op"]
        row = self.load(request["load"])
        if op == "Create":
            valid = 0 < request["units"] <= 1_000_000 and request["start"] < request["end"]
            return 0 if valid and row is None else None
        if row is None:
            return None
        if op == "Assign":
            if row["status"] != "Open" or request["driver"] not in self.qualified:
                return None
            for key in self.events:
                booked = self.load(key)
                if booked.get("vehicle") != request["vehicle"] or not booked["remaining"]:
                    continue
                if max(row["start"], booked["start"]) < min(row["end"], booked["end"]):
                    return None
            return 0
        if op == "Dispatch":
            return 0 if row["status"] == "Assigned" and row["driver"] in self.qualified else None
        if row["status"] != "InTransit":
            return None
        if op == "Complete":
            return row["remaining"]
        if op != "RecordDelivery":
            raise ValueError(op)
        return request["units"] if 0 < request["units"] <= row["remaining"] else None

    def apply(self, request):
        """Record one well-formed command or fixture edit and return its expected decision."""
        if request["op"] == "Qualify":
            if request["enabled"]:
                self.qualified.add(request["driver"])
            else:
                self.qualified.discard(request["driver"])
            return {"result": "OK"}
        key = request["id"]
        if key in self.commands:
            original, reply = self.commands[key]
            return dict(reply) if original == request else {"result": "Conflict"}
        delta = self.decide(request)
        reply = {"result": "Rejected"}
        if delta is not None:
            stream = self.events[request["load"]]
            stream.append((deepcopy(request), delta))
            reply = dict(result="Accepted", revision=len(stream))
        self.commands[key] = (deepcopy(request), reply)
        return dict(reply)

    def observe(self):
        """Build complete ordered observations independently of the application response."""
        loads = [self.load(key) for key in sorted(self.events)]
        history = [dict(load=key, revision=i, id=c["id"], op=c["op"], units=delta)
                   for key in sorted(self.events)
                   for i, (c, delta) in enumerate(self.events[key], 1)]
        return dict(loads=loads, search=deepcopy(loads), history=history)
