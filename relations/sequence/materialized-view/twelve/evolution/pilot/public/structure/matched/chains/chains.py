"""Schedule independent cumulative Load Search sessions without crossing trials or arms."""
import random

from broad import STAGES
from matched import ARMS


def plan():
    """Balance first-arm order in each stage and bind each successor to one sealed submission."""
    rng = random.Random(166305)
    trials = list(range(1, 5))
    previous = {}
    for stage in STAGES:
        rng.shuffle(trials)
        for trial in trials:
            order = ARMS if (stage + trial) % 2 else ARMS[::-1]
            for arm in order:
                name = f"gpt-{arm}-cumulative-{stage}-{trial}"
                yield dict(name=name, provider="gpt", arm=arm, stage=stage, trial=trial,
                           style="cumulative", previous=previous.get((trial, arm)))
                previous[trial, arm] = name
