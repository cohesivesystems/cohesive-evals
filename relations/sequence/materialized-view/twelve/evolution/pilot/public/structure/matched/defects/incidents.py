"""Qualify incident applications and both possible partial fixes through the existing driver."""
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import argparse
from pathlib import Path

from controls import exercise
from symptoms import inputs, mutate


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matched", "locked", "matrix", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(partial(exercise, args=args, mutation=mutate), inputs()))
