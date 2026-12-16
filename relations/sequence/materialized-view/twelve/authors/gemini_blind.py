"""Add one Gemini reader to every archived blind case without reshuffling prior authors."""
import argparse
from contextlib import nullcontext
import asyncio
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from blind_grade import BLIND
from blind_replay import replay
from blind_report import score_answer
from blind_run import stage
from budget import CALIBRATION
from cohesive_evals.evidence import dump, read_json, sha
from collect import counters, fingerprint
from evaluate import HOLDOUT
from gemini_author import MODEL, api_key, run, workspace
from participant import files
from reader import HERE, folder_for, original
from repair_grade import EXTRA
from repair_report import checked_grade
from size import measure


def schedule(prior, runtime):
    """Validate the frozen dependencies and preserve GPT slot order across all 18 pairs."""
    for name, digest in prior["inputs"].items():
        if sha(HERE / name) != digest:
            raise ValueError(f"Changed blind benchmark input {name}")
    if (sha(runtime / "node-linux") != prior["node"]
            or fingerprint(files(runtime / "node/node_modules")) != prior["modules"]):
        raise ValueError("Different Node runtime")
    rows = [r for r in prior["runs"] if r["provider"] == "gpt"]
    if len(rows) != 18 or {r["clean"] for r in rows} != set(prior["cases"]):
        raise ValueError("Incomplete paired assignment")
    return rows


def prepare(folder, prior, row, runtime, calibration):
    """Reject drift in participant files, prompt, dependency manifests or image before dispatch."""
    cell = dict(row, provider="gemini")
    work, request, image, mounts, inputs, filename = stage(folder, cell, runtime, calibration)
    prompt = CALIBRATION.prompt(request)
    case = prior["cases"][row["clean"]]
    if (sha(original(cell)) != row["clean"] or sha(BLIND / case["filename"]) != row["initial"]
            or sha(work / filename) != row["initial"] or fingerprint(prompt) != row["prompt"]
            or fingerprint(inputs) != row["inputs"] or image != row["image"]):
        raise ValueError(f"Participant mismatch for {row['filename']}")
    dispatch = dict(model=MODEL, image=image, prompt=row["prompt"], inputs=row["inputs"],
                    initial=row["initial"], arm=row["arm"], trial=row["trial"])
    return work, prompt, image, mounts, filename, dispatch


async def attempt(client, folder, prepared):
    """Freeze one valid participant stop, refusing to overwrite interrupted sessions."""
    work, prompt, image, mounts, filename, dispatch = prepared
    dump(folder / "dispatch.json", dispatch)
    async with workspace(work, image, mounts) as shell:
        await run(client, shell, prompt, folder)
    source = work / filename
    if work.is_symlink() or source.is_symlink() or not source.is_file() or source.stat().st_size > 500_000:
        raise ValueError("Invalid submission")
    answer = work / "answer.json"
    if answer.is_file() and not answer.is_symlink() and answer.stat().st_size <= 16384:
        shutil.copyfile(answer, folder / "answer.json")
    shutil.copyfile(source, folder / ("submission" + source.suffix))


def collect(folder, prior, row, dispatch, destination):
    """Reconcile a Gemini submission against the same database controls and counters."""
    if read_json(folder / "dispatch.json") != dispatch:
        raise ValueError("Different archived dispatch")
    session = read_json(folder / "session.json")
    if session["stop"] not in ("completed", "token-budget", "wall-budget"):
        raise ValueError("Incomplete Gemini session")
    source = folder / ("submission" + original(row).suffix)
    initial = folder / ("initial" + source.suffix)
    if sha(initial) != row["initial"]:
        raise ValueError("Changed input")
    grade = checked_grade(folder / "grade", row["arm"], source, row["gradeImages"], HOLDOUT + EXTRA)
    result = dict(dispatch, **grade, **counters(folder, session), provider="gemini", writer=row["writer"],
                  clean=row["clean"], gradeImages=row["gradeImages"], version=session["version"],
                  stop=session["stop"], seconds=session["elapsedSeconds"], thinking=session["thinking"])
    if (result["charged"] >= CALIBRATION.limit) != (result["stop"] == "token-budget"):
        raise ValueError("Invalid Gemini stop")
    target = destination / str(row["trial"]) / (folder.name + source.suffix)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    result["filename"] = str(target.relative_to(destination))
    diff = subprocess.run(["git", "diff", "--no-index", "--numstat", initial, source],
                          capture_output=True, text=True)
    if diff.returncode not in (0, 1):
        diff.check_returncode()
    result["added"], result["removed"] = map(int, diff.stdout.split()[:2]) if diff.returncode else (0, 0)
    score_answer(folder, result, prior["cases"][row["clean"]])
    result["before"] = row["before"]
    return result


async def campaign(root, runtime, calibration, check, offline=False):
    """Preflight every case before a live request, then resume only frozen submissions."""
    prior = read_json(BLIND / "results.json")
    rows = schedule(prior, runtime)
    for row in rows:
        with TemporaryDirectory() as tmp:
            prepare(Path(tmp), prior, row, runtime, calibration)
    if check:
        print("Verified all 18 paired inputs")
        return
    from google import genai

    root.mkdir(parents=True, exist_ok=True)
    destination = root / "results"
    plan = dict(model=MODEL, prior=sha(BLIND / "results.json"), sdk=genai.__version__,
                controller={p: sha(HERE / p) for p in ("gemini_author.py", "gemini_blind.py")},
                order=[row["clean"] for row in rows])
    if (root / "plan.json").exists() and read_json(root / "plan.json") != plan:
        raise ValueError("Cannot resume with a different plan")
    if offline and not (root / "plan.json").exists():
        raise ValueError("No archived plan")
    if not offline:
        dump(root / "plan.json", plan)
    runs = []
    async with (nullcontext() if offline else genai.Client(api_key=api_key(), vertexai=False).aio) as client:
        for row in rows:
            folder = folder_for(root, dict(row, provider="gemini"))
            source = folder / ("submission" + original(row).suffix)
            if offline and not (folder / "grade/grade.json").is_file():
                raise ValueError(f"No archived grade for {folder}")
            if not folder.exists():
                folder.parent.mkdir(exist_ok=True)
                await attempt(client, folder, prepare(folder, prior, row, runtime, calibration))
            elif not source.is_file():
                raise RuntimeError(f"Review interrupted provider setup or session in {folder}")
            if not (folder / "grade/grade.json").exists():
                replay(row["arm"], source, folder / "grade", runtime, calibration)
            with TemporaryDirectory() as tmp:
                dispatch = prepare(Path(tmp), prior, row, runtime, calibration)[-1]
            result = collect(folder, prior, row, dispatch, destination)
            runs.append(result)
            print(result["filename"], result["kind"], result["charged"], flush=True)
    version, sizes = measure([destination / r["filename"] for r in runs])
    if version != prior["cloc"] or len({r["version"] for r in runs}) != 1:
        raise ValueError("Different cloc or mixed Gemini revisions")
    for result in runs:
        result["after"] = sizes[destination / result["filename"]]
    dump(destination / "results.json", dict(**plan, cloc=version, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "runtime", "calibration"):
        parser.add_argument(name, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    asyncio.run(campaign(args.root.resolve(), args.runtime.resolve(), args.calibration.resolve(),
                         args.check, args.offline))
