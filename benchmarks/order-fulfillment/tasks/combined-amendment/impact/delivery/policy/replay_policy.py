"""Replay the sealed C4 Cohesive reference with SDK-managed subscription versions."""

import argparse
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import qualify_c4 as c4
from qualify_c3 import c2, dump, prior, read_json, sha, upgrade

MANIFEST = "f59e698aeb50d0b83887939e3d487d3c750bb97e1176ce9c9b54b6ad28ebd8db"
ARM = "cohesive"


def prepare(root, work, feed):
    """Reconstruct and verify frozen C4 before upgrading a private copy."""
    original = read_json(c4.HERE / "results.json")
    for path, digest in original["inputs"].items():
        if sha(c4.HERE / path) != digest:
            raise ValueError(f"Changed C4 input {path}")
    shutil.copytree(root / "reference", work)
    overlay = prior.i8.intake.history.overlay
    overlay(work, c4.HERE / "cohesive.patch")
    parent = c2.parent.digest(work)
    if parent != original["references"][ARM]["source"]:
        raise ValueError("Unexpected original C4 source")
    upgrade(work, feed, "375f76b5", MANIFEST)
    overlay(work, HERE / "policy.patch")
    return parent


def replay(root, feed, out):
    """Run the original forecast and delivery scenarios against separate sealed restores."""
    pin = c4.inputs(root, ARM)
    work = out / "reference"
    parent = prepare(root, work, feed)
    keys = read_json(c2.HERE.parent / "results.json")["references"][ARM]["repeat"]["handoff"]["keys"]
    result = dict(arm=ARM, parent=parent, source=c2.parent.digest(work), manifest=MANIFEST,
                  sdk=read_json(feed / "dependency-manifest.json")["sourceRevision"],
                  patch=sha(HERE / "policy.patch"), baseline=sha(c4.HERE / "results.json"),
                  previews={}, cases={})
    with c2.compiled(work, ARM) as app:
        for current in c4.c3.SCHEDULE:
            archive = pin["runs"][str(current)]["archive"]
            forecasts = {item.label: prior.expected(keys[prior.i8.POST], item)
                         for item in prior.CASES if item.current == current}
            with c2.parent.carried_database(app[0], root / f"r{current}.dump", archive) as db:
                measured = c4.scenario(app, db, ARM, keys, current, dict(forecasts=forecasts))
                count = sum(len(measured["profiles"][name]["plans"]) for name in measured["schedule"])
                result["previews"][str(current)] = dict(archive=archive, count=count)
                dump(out / "progress.json", result)
        for current, name in c4.SCHEDULE:
            archive = pin["runs"][str(current)]["archive"]
            with c2.parent.carried_database(app[0], root / f"r{current}.dump", archive) as db:
                with c2.i7.external_service(app[0], c4.HERE / "customer.py", 8587,
                                            modules=(c4.WEBHOOKS / "receiver.py",)) as sink:
                    case = c4.run_case(app, db, sink, ARM, keys, current, name)
                    result["cases"][f"r{current}-{name}"] = case
                    dump(out / "progress.json", result)
    return dict(result, kind="passed")


def main():
    """Keep build and setup failures distinct from named behavioral failures."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("feed", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    result = dict(kind="setup")
    try:
        result = replay(args.root, args.feed, args.out)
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
