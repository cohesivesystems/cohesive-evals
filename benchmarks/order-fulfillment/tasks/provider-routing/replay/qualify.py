"""Replay P1 using a verified SDK release and the existing independent provider grader."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import qualify_routing as routing
from sdk_release import checked, relock

REVISION = "62d776dbf469a7349aa872ee3b6854b8074bfd1c"
MANIFEST = "36c097f077179cdd86f5edae8316b39d46e85b4d6daa57775052ae4dffde8f09"
ARCHIVE = routing.TASKS / "payment/evidence/cohesive"
CONTROLS = {
    "reroute": ("routing.sql", "route1:North:north-v1:", "route1:South:south-v1:",
                "inherited/unexpected-attempt/South"),
    "sticky": (routing.PROJECT / "PartnerReservations.cs", ".Select(selected)", '.Select("North")',
               "first-new/wrong-provider"),
}


def stage(parent, feed, work):
    """Verify the frozen v1 tree and replace its older, differently composed SDK feed in a copy."""
    if routing.files(parent) != routing.read_json(ARCHIVE / "checkpoint.json")["source"]:
        raise ValueError("Expected the original v1 Cohesive parent")
    manifest = routing.read_json(checked(feed / "dependency-manifest.json", MANIFEST))
    if manifest["sourceRevision"] != REVISION:
        raise ValueError("Wrong SDK revision")
    shutil.copytree(parent, work)
    # The original feed includes unused simulation packages. Replace only the SDK family.
    for package in (work / "packages").glob("Cohesive.*.4709a416.nupkg"):
        package.unlink()
    for package in manifest["packages"]:
        asset = checked(feed / package["file"], package["sha256"])
        shutil.copyfile(asset, work / "packages" / asset.name)
    app = work / routing.PROJECT
    project = app / "Fulfillment.Application.csproj"
    routing.replace(project, 'Include="Cohesive.Integrations"', 'Include="Cohesive.Adapters.Postgres.Integrations"')
    project.write_text(project.read_text().replace("4709a416", REVISION[:8]))
    subprocess.run(["git", "apply", "--no-index", str(HERE / "application.patch")], cwd=work, check=True)
    (app / "PartnerReservationStore.cs").unlink()
    shutil.copyfile(HERE / "PartnerReservations.cs", app / "PartnerReservations.cs")
    shutil.copyfile(HERE / "routing.sql", work / "routing.sql")
    relock(work, str(routing.PROJECT))


def qualify(parent, feed, output, handoff):
    """Run distinct restores for the candidate and controls. Require the intended behavioral failures."""
    output.mkdir(parents=True)
    if handoff is None:
        handoff = output
        pin = routing.prepare(parent, ARCHIVE, handoff)
        routing.dump(output / "pin.json", pin)
    else:
        pin = routing.read_json(handoff / "pin.json")
        if pin != routing.read_json(HERE.parent / "cohesive-results.json")["handoff"]:
            raise ValueError("Provided handoff differs from the published P1 inputs")
    reference = output / "reference"
    stage(parent, feed, reference)
    cases = {}
    for name in ("reference", *CONTROLS):
        work = output / name
        if name in CONTROLS:
            shutil.copytree(reference, work)
            path, anchor, replacement, expected = CONTROLS[name]
            routing.replace(work / path, anchor, replacement)
        try:
            result = routing.grade(work, ARCHIVE, handoff, pin)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            routing.dump(output / (name + ".json"), dict(kind="setup", error=type(error).__name__))
            raise
        routing.dump(output / (name + ".json"), result)
        print(name, result["kind"], result.get("assertion", ""), flush=True)
        if name == "reference":
            if result["kind"] != "passed":
                raise RuntimeError(f"Reference failed: {result}")
        elif result["kind"] != "behavioral" or result["assertion"] != expected:
            raise RuntimeError(f"Missed {name}: {result}")
        cases[name] = result
    inputs = ("application.patch", "routing.sql", "PartnerReservations.cs", "qualify.py", "../qualify_routing.py",
              "../task.md", "../observed_provider.py", "../south.py")
    routing.dump(output / "results.json", dict(
        arm="cohesive", sdk=REVISION, manifest=MANIFEST, handoff=pin, cases=cases,
        inputs={name: routing.sha(HERE / name) for name in inputs},
        application=routing.files(reference / routing.PROJECT)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path)
    parser.add_argument("feed", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--handoff", type=Path, help="Reuse the original #520 Cohesive handoff")
    args = parser.parse_args()
    qualify(args.parent.resolve(), args.feed.resolve(), args.output.resolve(), args.handoff)
