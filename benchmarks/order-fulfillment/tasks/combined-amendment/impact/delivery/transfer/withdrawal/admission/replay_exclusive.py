"""Replay C7 on a verified local SDK feed using the original C6 parent and unmodified grader."""

import argparse
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from qualify_c7 import HERE, c2, dump, prior, qualify, read_json, sha
from sdk_release import upgrade

REPLAY = HERE / "exclusive"
REACTION = HERE / "reaction"
CHANNEL = HERE / "channel"


def prepare(previous, feed, staging, replay=REPLAY):
    """Build a disposable binary overlay so the sealed runner can verify its usual C6 input."""
    frozen = read_json(HERE / "results.json")
    for name, digest in frozen["inputs"].items():
        if sha(HERE / name) != digest:
            raise ValueError("Changed C7 input " + name)
    source = previous / "reference"
    if c2.parent.digest(source) != frozen["references"]["cohesive"]["parent"]:
        raise ValueError("Expected the original Cohesive C6 application")
    manifest = (replay / "sdk.sha256").read_text().strip()
    original = staging / "a"
    candidate = staging / "b"
    shutil.copytree(source, original)
    shutil.copytree(source, candidate)
    upgrade(candidate, feed, frozen["sdk"][:8], manifest)
    prior.i8.intake.history.overlay(candidate, replay / "cohesive.patch")
    # Keep packages out of Git. The only persisted changes are the application
    # patch, the feed manifest and the evidence for the exact resulting tree.
    overlay = staging / "upgrade.patch"
    with overlay.open("wb") as output:
        diff = subprocess.run(
            ["git", "diff", "--binary", "--no-index", "--no-renames", "--no-prefix", "a", "b"],
            cwd=staging, stdout=output, check=False)
    if diff.returncode != 1:
        raise ValueError("Could not prepare SDK replay overlay")
    return overlay, c2.parent.digest(candidate)


def main():
    """Run all frozen schedules and classify build, setup and observable failures separately."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "previous", "feed", "out"):
        parser.add_argument(name, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--reaction", action="store_const", dest="replay", const=REACTION,
                      help="Use the declared route policy and its SDK pin")
    mode.add_argument("--channel", action="store_const", dest="replay", const=CHANNEL,
                      help="Use named feeds and compiled provider routing")
    parser.set_defaults(replay=REPLAY)
    args = parser.parse_args()
    replay = args.replay
    args.out.mkdir(parents=True)
    result = dict(kind="setup")
    try:
        with TemporaryDirectory(dir=args.out.resolve()) as temporary:
            overlay, expected = prepare(args.previous, args.feed, Path(temporary), replay)
            grade = qualify(argparse.Namespace(arm="cohesive", root=args.root, previous=args.previous,
                                               out=args.out, overlay=overlay, only=None))
            if grade["source"] != expected:
                raise ValueError("Graded tree does not match the prepared application")
            result = dict(grade, sdk=read_json(args.feed / "dependency-manifest.json")["sourceRevision"],
                          manifest=sha(args.feed / "dependency-manifest.json"),
                          applicationPatch=sha(replay / "cohesive.patch"))
    except c2.parent.BuildFailure as error:
        result = dict(kind="build", detail=str(error))
    except c2.i7.prior.WrongObservation as error:
        result = error.result
    finally:
        dump(args.out / "result.json", result)
        print(result["kind"], result.get("assertion", ""))
    raise SystemExit(result["kind"] != "passed")


if __name__ == "__main__":
    main()
