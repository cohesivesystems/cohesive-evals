"""Compare observed output from all eight pairs to the stage 22 key before author dispatch."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import json
from pathlib import Path
import secrets
import subprocess
import sys

from cohesive_evals.evidence import dump, sha
from lab import BASE, SDK, database, mounts, packet, participant
from read_layers import oracle


def probe():
    """Use the public probe order and ten independent before/after images for local qualification only."""
    text = (BASE / "questions.md").read_text()
    probes = text.split("market, time)\n")[1].split("\n\nAll loads")[0].splitlines()
    assignments = []
    for i, line in enumerate(probes):
        root, unit, market, instant = line.split()
        zone = "null" if market == "null" else json.dumps(market)
        assignments.append(f'new("a{i}","{root}","{unit}",{zone},{instant})')
    return "var sample = new Sample([" + ",".join(assignments) + """],
        [new("e","t")], [new("t","Live")],
        [new("p","e","W",10,"Pair",20), new("q","e","W",40,"")],
        [new("u","e",5,"Early"), new("v","e",15,"Unit",25), new("w","e",35,"Late",38),
         new("g","g",8,"Ghost",12)],
        [new("x","W",5,"West",30), new("y","W",45,"Again"), new("z","E",10,"East")]);
var p = sample.Pairs;
var u = sample.Units;
var m = sample.Markets;
await sample.RunAsync(
    (p[0] with { Name="was" },p[0]), (u[1] with { Name="was" },u[1]),
    (u[1] with { ExpiresAt=31 },u[1]), (new UnitName("d","e",22,"Gone",24),null),
    (m[0] with { Name="was" },m[0]), (null,m[0]),
    (new MarketName("y","E",12,"Moved",15),m[1]),
    (new EquipmentType("t","was"),sample.Types[0]),
    (u[3] with { Name="was" },u[3]), (p[1] with { Name="was" },p[1]));
"""


def qualify(args, arm, trial):
    """Run an isolated worksheet through both snapshots, separating setup errors from value mismatches."""
    previous, feed, root = args
    label = f"{arm}-{trial}"
    folder = root / "qualification" / label
    work = folder / "work"
    packet(previous, work, arm, trial, True)
    check = folder / "check.cs"
    check.write_text(probe())
    container = "sample-check-" + secrets.token_hex(6)
    command = participant(container, work, SDK, False, mounts(feed / arm / "feed"))
    subprocess.run([*command, "sleep", "600"], check=True, stdout=subprocess.DEVNULL)
    try:
        with database(container) if arm == "Conventional" else nullcontext():
            subprocess.run(["docker", "exec", "-i", container, "sh", "-c", "cat >/tmp/check.cs"],
                           input=check.read_bytes(), check=True)
            run = subprocess.run(["docker", "exec", container, "sh", "run.sh", "/tmp/check.cs"],
                                 text=True, capture_output=True, timeout=180)
            (folder / "log").write_text(run.stdout + run.stderr)
            run.check_returncode()
    finally:
        subprocess.run(["docker", "stop", "-t", "1", container], check=True, stdout=subprocess.DEVNULL)
    lines = [json.loads(s) for s in run.stdout.splitlines() if s.startswith("[")]
    if len(lines) != 4:
        raise ValueError("Unexpected harness output")
    observed = dict(names=lines[0], owners=["".join(ids) for ids in lines[1]],
                    future=lines[2], refresh=["".join(ids) for ids in lines[3]])
    if observed != oracle():
        raise ValueError(label, {k: v for k, v in observed.items() if v != oracle()[k]})
    print(label, "passed", flush=True)
    return dict(arm=arm, trial=trial, sources=[sha(work / f"s{s}/Search.cs") for s in (21, 22)],
                probe=sha(check), passed=56)


if __name__ == "__main__":
    args = list(map(Path, sys.argv[1:4]))
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(qualify, args, arm, int(t)) for t in sys.argv[4:] for arm in ("Cohesive", "Conventional")]
        results = [job.result() for job in jobs]
    dump(args[-1] / ("checks-" + "".join(sys.argv[4:]) + ".json"), results)
