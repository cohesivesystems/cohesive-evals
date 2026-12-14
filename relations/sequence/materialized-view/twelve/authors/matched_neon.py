"""Run six counterbalanced blind pairs with Gemini 4 Neon under a 200K budget."""
import argparse
import asyncio
from dataclasses import replace
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

import author
import gemini_author
from budget import CALIBRATION
from campaign import HERE, references
from cohesive_evals.evidence import dump, read_json, sha
from collect import fingerprint
from gemini_author import MODEL, api_key
from gemini_blind import attempt
from matched_cases import BLIND, SEED, controls, schedule, source
from participant import SDK, files

POLICY = replace(CALIBRATION, limit=200_000)
LANES = ((1, 5), (2, 6), (3, 4))


def stage(folder, case, layout, calibration):
    """Prepare the same participant feed, task and project with only the layout opt-in varied."""
    work, feed = author.prepare(folder, "Conventional", 7, package_only=True)
    shutil.copytree(calibration / "new-candidate/lib", feed / "lib")
    references(work / "Search.csproj")
    text = source(case, layout, case["labels"])
    for path in (work / "Search.cs", folder / "initial.cs"):
        path.write_text(text)
    prompt = POLICY.prompt((BLIND / "task.md").read_text().replace("FILE", "Search.cs"))
    inputs = {**files(work), **files(feed)}
    dispatch = dict(pair=case["pair"], layout=layout, model=MODEL, limit=POLICY.limit, image=SDK,
                    initial=inputs.pop("Search.cs"), common=fingerprint(inputs), prompt=fingerprint(prompt))
    return work, prompt, SDK, ["-v", f"{feed}:/feed:ro"], "Search.cs", dispatch


def plan(root, runtime, calibration):
    """Validate the 12 controls, pinned runner and paired dispatch manifests before spending tokens."""
    import google.genai

    prior = read_json(HERE / "neon/results.json")
    if prior["sdk"] != google.genai.__version__ or prior["prior"] != sha(BLIND / "results.json"):
        raise ValueError("Changed Gemini SDK or study")
    for name, value in {**prior["controller"], **read_json(BLIND / "results.json")["inputs"]}.items():
        if sha(HERE / name) != value:
            raise ValueError(f"Changed study input {name}")
    cases = schedule(calibration)
    manifests = []
    for case in cases:
        for layout in case["order"]:
            verified = controls(root, case, layout, runtime, calibration)
            with TemporaryDirectory() as tmp:
                dispatch = stage(Path(tmp), case, layout, calibration)[-1]
            if dispatch["initial"] != verified["input"]["source"]:
                raise ValueError("Dispatch differs from database control")
            manifests.append(dispatch)
    if len({(d["prompt"], d["common"], d["image"]) for d in manifests}) != 1:
        raise ValueError("Different participant materials")
    return dict(model=MODEL, sdk=prior["sdk"], seed=SEED, limit=POLICY.limit, cases=cases,
                lanes=[list(lane) for lane in LANES], dispatch=manifests, prior=sha(HERE / "neon/results.json"),
                scripts={p: sha(HERE / p) for p in ("matched_cases.py", "matched_neon.py")})


async def launch(root, calibration, assignment, lane):
    """Run a dedicated worker process, preserving prior frozen or interrupted sessions."""
    from google import genai

    # The frozen controller reads its process-local policy when creating each Meter.
    # Change that same policy for the prompt and the live stop without editing #242.
    gemini_author.CALIBRATION = POLICY
    async with genai.Client(api_key=api_key(), vertexai=False).aio as client:
        for number in LANES[lane]:
            case = assignment["cases"][number - 1]
            for layout in case["order"]:
                folder = root / str(number) / layout
                if (folder / "submission.cs").exists():
                    continue
                if folder.exists():
                    raise RuntimeError(f"Inspect interrupted session at {folder}")
                prepared = stage(folder, case, layout, calibration)
                if prepared[-1] not in assignment["dispatch"]:
                    raise ValueError("Unplanned participant")
                print(number, layout, "start", flush=True)
                await attempt(client, folder, prepared)
                session = read_json(folder / "session.json")
                print(number, layout, session["stop"], session["budget"]["charged"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "runtime", "calibration"):
        parser.add_argument(name, type=lambda arg: Path(arg).resolve())
    parser.add_argument("--lane", type=int, choices=range(len(LANES)))
    args = parser.parse_args()
    assignment = plan(args.root, args.runtime, args.calibration)
    manifest = args.root / "plan.json"
    if args.lane is None:
        if manifest.exists():
            raise FileExistsError(manifest)
        dump(manifest, assignment)
    else:
        if read_json(manifest) != assignment:
            raise ValueError("Campaign plan changed")
        asyncio.run(launch(args.root, args.calibration, assignment, args.lane))
