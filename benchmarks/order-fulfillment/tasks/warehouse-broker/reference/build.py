"""Assemble a development broker reference on an admitted warehouse without touching frozen session files."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "reassignment"))
from repair import insert


def build(source, output):
    """Retain the condition's query and publication, replacing its line transport with the two broker groups."""
    shutil.copytree(source, output)
    project = output / "src/Fulfillment.Application"
    shutil.copyfile(HERE / "WarehouseBroker.cs", project / "WarehouseBroker.cs")
    shutil.copyfile(HERE / "cutover.sql", output / "broker.sql")
    insert(project / "Fulfillment.Application.csproj", "</Project>", '<ItemGroup><PackageReference Include="Confluent.Kafka" Version="[2.8.0]" /></ItemGroup></Project>')
    insert(project / "Program.cs", "builder.Services.AddHostedService<ReviewService>();", """builder.Services.AddHostedService<ReviewService>();
builder.Services.AddHostedService<WarehouseRelay>();
foreach (var group in new[] { "warehouse-search", "fulfillment-reviews" })
    builder.Services.AddSingleton<IHostedService>(p => new BrokerSubscriber(p.GetRequiredService<NpgsqlDataSource>(), group));""")
    insert(project / "WarehousePublication.cs", '''        await using var events = new NpgsqlCommand("SELECT index_warehouse_line_events()", conn, tx);
        await events.ExecuteNonQueryAsync(ct);
''', "")
    with TemporaryDirectory() as cache:
        subprocess.run(["dotnet", "restore", str(project), "--packages", cache, "--force-evaluate"], cwd=output, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.source.resolve(), args.output.resolve())
