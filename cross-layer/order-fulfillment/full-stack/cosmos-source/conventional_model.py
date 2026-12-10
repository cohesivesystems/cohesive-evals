"""Exhaust the conventional partition-delivery model and exercise seeded schedules without a Cohesive runtime."""
from collections import deque
from dataclasses import dataclass, replace
import json
import random


@dataclass(frozen=True)
class Partition:
    """Durable state for one event identity, including the independently acknowledged cursor."""

    committed: bool = False
    writes: int = 0
    acknowledged: bool = False


ACTIONS = ("commit-low", "commit-high", "deliver-low", "deliver-high", "ack-low", "ack-high",
           "abort", "stale-write", "crash")
INITIAL = (Partition(), Partition())


def apply(state, action, global_watermark=False):
    """Apply one scheduled action. A faulty global cursor may acknowledge unseen work in another partition."""
    if action in ("abort", "stale-write", "crash"):
        return state
    verb, key = action.split("-")
    index = 0 if key == "low" else 1
    row = state[index]
    skipped = global_watermark and index == 0 and state[1].writes > 0
    if verb == "commit":
        row = replace(row, committed=True)
    elif verb == "deliver" and row.committed and not skipped:
        row = replace(row, writes=1)
    elif verb == "ack" and row.committed and (row.writes or skipped):
        row = replace(row, acknowledged=True)
    return (state[0], row) if index else (row, state[1])


def valid(state):
    """Enumerate the permitted durable lifecycle of one partition independently of the step implementation."""
    permitted = {(False, 0, False), (True, 0, False), (True, 1, False), (True, 1, True)}
    return all((row.committed, row.writes, row.acknowledged) in permitted for row in state)


def explore(mutant=False):
    """Visit the reachable graph to closure, retaining a shortest safety violation when one exists."""
    visited = {INITIAL}
    queue = deque([(INITIAL, ())])
    edges = 0
    while queue:
        state, path = queue.popleft()
        for action in ACTIONS:
            edges += 1
            after = apply(state, action, mutant)
            if not valid(after):
                return len(visited), edges, (*path, action)
            if after not in visited:
                visited.add(after)
                queue.append((after, (*path, action)))
    return len(visited), edges, None


def qualify():
    """Require exhaustive coverage of both independent partitions and check each seeded execution prefix."""
    states, edges, witness = explore()
    if witness or states != 4**2:
        raise AssertionError((states, witness))
    _, _, broken = explore(True)
    if broken is None:
        raise AssertionError("The global-watermark defect was missed")
    for seed in range(64):
        rng = random.Random(seed)
        state = INITIAL
        for _ in range(32):
            state = apply(state, rng.choice(ACTIONS))
            if not valid(state):
                raise AssertionError((seed, state))
    return dict(states=states, edges=edges, seeds=64, actionsPerSeed=32, mutantWitness=broken)


if __name__ == "__main__":
    print(json.dumps(qualify(), indent=2))
