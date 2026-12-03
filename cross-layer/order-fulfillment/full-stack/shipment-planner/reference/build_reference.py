"""Wire the read-only planning reference into the admitted host with the official pinned inference client."""
import argparse
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent


def prepare(source, output):
    """Copy the candidate, attach the endpoint and restore its new dependency lock from the local-only feed."""
    shutil.copytree(source, output)
    host = output / "src/Fulfillment.Application"
    shutil.copyfile(HERE / "ShipmentPlanner.cs", host / "ShipmentPlanner.cs")
    project = host / "Fulfillment.Application.csproj"
    program = host / "Program.cs"
    for file, anchor, replacement in [
        (project, "</Project>", '<ItemGroup><PackageReference Include="OpenAI" Version="[2.15.0]" /></ItemGroup></Project>'),
        (program, 'app.MapGet("/orders/{id}/actions"', '''var planner = new ShipmentPlanner(builder.Configuration);
app.MapPost("/shipment-plans", planner.Plan);
app.MapGet("/orders/{id}/actions"''')
    ]:
        text = file.read_text()
        if text.count(anchor) != 1:
            raise ValueError(f"Unexpected host anchor in {file}")
        file.write_text(text.replace(anchor, replacement))
    with TemporaryDirectory() as cache:
        subprocess.run(["dotnet", "restore", str(host), "--force-evaluate", "--packages", cache], cwd=output, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.source.resolve(), args.output.resolve())
