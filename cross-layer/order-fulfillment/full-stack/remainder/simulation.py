"""Run the cancellation transaction model with the Simulation and Assurance packages from a native arm."""
import argparse
import json
from pathlib import Path
from offline_release import HERE, command, compiled_host


def verify(work):
    """Build in the isolated host and return the model-check, fault-control and deterministic schedule counts."""
    packages = json.loads((work / "src/Fulfillment.Application/packages.lock.json").read_text())
    version = packages["dependencies"]["net10.0"]["Cohesive.Transitions"]["resolved"]
    project = ('<Project Sdk="Microsoft.NET.Sdk.Web"><PropertyGroup><OutputType>Exe</OutputType></PropertyGroup>'
               f'<ItemGroup><PackageReference Include="Cohesive.Simulation.Assurance" Version="[{version}]"/>'
               '</ItemGroup></Project>')
    with compiled_host(work) as (host, build):
        build.check_returncode()
        command(host, "mkdir", "Simulation")
        for filename, content in (("Suite.csproj", project), ("Program.cs", (HERE / "offline/CancellationSimulation.cs").read_text())):
            command(host, "sh", "-ec", 'printf "%s" "$1" > "$2"', "sh", content, "Simulation/" + filename)
        built = command(host, "dotnet", "build", "Simulation", "-m:1", check=False)
        if built.returncode:
            raise RuntimeError(built.stdout + built.stderr)
        run = command(host, "dotnet", "Simulation/bin/Debug/net10.0/Suite.dll", check=False)
        if run.returncode:
            raise RuntimeError(run.stdout + run.stderr)
        return json.loads(run.stdout)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(verify(args.work.resolve()), indent=2) + "\n")
