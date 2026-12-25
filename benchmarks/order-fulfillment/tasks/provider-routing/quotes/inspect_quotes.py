"""Check three release destinations and model response schedules separately from the live grade."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from unittest.mock import patch

from verify_quotes import ACCOUNTS, HERE, p1, p4
from challenge import checked, inspect_effects


def simulate(root, sdk, work):
    """Drive the SDK from the release commit using its source-only Simulation and Assurance projects."""
    build = root / "build"
    subprocess.run(["dotnet", "build", str(HERE / "simulation/Quotes.csproj"), "--artifacts-path", str(build),
                    f"-p:CohesiveRoot={sdk}", f"-p:ReferenceRoot={work}", "-m:3", "-p:NuGetAudit=false", "-nr:false"],
                   check=True)
    output = subprocess.check_output(["dotnet", str(build / "bin/Quotes/debug/Quotes.dll")], text=True)
    return json.loads(output)


def inspect(folder, sdk, output):
    """Require clean pinned inputs and reuse P4's actual settlement and release transition probe."""
    work, report = checked(folder, "cohesive")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=sdk, text=True).strip()
    if report["sdk"]["revision"] != revision or report["quotes"]["kind"] != "passed":
        raise ValueError("Expected the qualified P5 release and application")
    subprocess.run(["git", "diff", "--quiet", "HEAD", "--"], cwd=sdk, check=True)
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        model = simulate(root, sdk, work)
        probe = root / "Inspect.cs"
        shutil.copyfile(p4.HERE / "Inspect.cs", probe)
        p1.replace(probe, '"North", "South"', '"North", "South", "West"')
        p1.replace(probe, "    PartnerReservations.Register(builder);",
                   '    builder.Configuration["QuoteOrders:0"] = "order";\n    PartnerReservations.Register(builder);')
        p1.replace(probe, "    var wireKey = plan.Split(':', 3)[2];",
                   """    Require(plan.StartsWith("quote1:", StringComparison.Ordinal), "quoted order");
    var wireKey = plan.Split(':', 4)[3];""")
        with patch.object(inspect_effects, "HERE", root):
            inspect_effects.inspect(work, report)
    paths = ["inspect_quotes.py", "simulation/Quotes.csproj", "simulation/Program.cs", "../fallback/Inspect.cs",
             "../preferences/challenge.py", "../compensation/inspect_effects.py"]
    p1.dump(output, dict(sdk=revision, application=report["application"], providers=ACCOUNTS, model=model,
                         inputs={name: p1.sha(HERE / name) for name in paths}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("folder", "sdk", "output"):
        parser.add_argument(argument, type=Path)
    args = parser.parse_args()
    inspect(args.folder.resolve(), args.sdk.resolve(), args.output.resolve())
