"""Wire the read-only planning reference into the admitted host with the official pinned inference client."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent


sys.path.insert(0, str(HERE.parents[1] / "driver"))
from sdk_release import upgrade


def prepare(source, output, arm, feed):
    """Copy the candidate, attach the endpoint and restore its new dependency lock from the local-only feed."""
    shutil.copytree(source, output)
    host = output / "src/Fulfillment.Application"
    native = arm != "conventional"
    for file in ["ShipmentPlanner.cs", "ProviderClient.cs"] + (["CohesiveOperations.cs"] if native else []):
        shutil.copyfile(HERE / file, host / file)
    factory = "new ProviderClient(builder.Configuration)"
    extra = ""
    if native:
        factory = f"new ModelOperations({factory})"
        extra = '<PackageReference Include="Cohesive.Integrations" Version="[0.1.0-eval.6eff41fc]" />'
    project = host / "Fulfillment.Application.csproj"
    program = host / "Program.cs"
    for file, anchor, replacement in [
        (project, "</Project>", '<ItemGroup><PackageReference Include="OpenAI" Version="[2.15.0]" />' + extra + '</ItemGroup></Project>'),
        (program, 'app.MapGet("/orders/{id}/actions"', f'''var planner = new ShipmentPlanner(builder.Configuration, () => {factory});
app.MapPost("/shipment-plans", planner.Plan);
app.MapGet("/orders/{{id}}/actions"''')
    ]:
        text = file.read_text()
        if text.count(anchor) != 1:
            raise ValueError(f"Unexpected host anchor in {file}")
        file.write_text(text.replace(anchor, replacement))
    if native:
        if feed is None:
            raise ValueError("Supply the published eval-sdk-038c8b55 with --feed")
        upgrade(output, feed, "6eff41fc", "5ab73aaac7fde5b4b2a77d6968bd7365aebae683c260aab0b935cb73e0ea1a2a",
                "37a6641c7fcbd06948f62743702fd32203bef619bbcee2bfb205ce3dc8ddd089")
        return
    with TemporaryDirectory() as cache:
        subprocess.run(["dotnet", "restore", str(host), "--force-evaluate", "--packages", cache], cwd=output, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("arm", choices=["conventional","cohesive","cohesive-mcp"])
    parser.add_argument("--feed", type=Path)
    args = parser.parse_args()
    prepare(args.source.resolve(), args.output.resolve(), args.arm, args.feed)
