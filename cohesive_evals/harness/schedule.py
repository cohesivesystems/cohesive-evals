"""Build matched trial blocks without launching any participant processes."""

import random


def blocks(models, tasks, conditions, repeats, seed):
    """Randomize blocks and exposures reproducibly, rejecting duplicate or empty dimensions."""
    if type(repeats) is not int or repeats < 1 or type(seed) is not int:
        raise ValueError("Expected an integer seed and positive trial count")
    for values in (models, tasks, conditions):
        if not values or len(values) != len(set(values)):
            raise ValueError("Empty or repeated trial dimension")
    rng = random.Random(seed)
    groups = [(model, task, i) for model in models for task in tasks for i in range(1, repeats + 1)]
    rng.shuffle(groups)
    for model, task, repeat in groups:
        for arm in rng.sample(conditions, len(conditions)):
            yield dict(model=model, task=task, repeat=repeat, arm=arm, seed=seed,
                       id=f"{model}-{task}-{repeat}-{arm}")
