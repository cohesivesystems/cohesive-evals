"""Prepare each development reference while preserving the frozen broker consumer and authoring experiments."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/"reassignment"))
from repair import insert
sys.path.insert(0, str(HERE.parents[1] / "driver"))
from sdk_release import upgrade


def prepare(source, output, native, sdk_feed=None):
    """Use the admitted gateway client for the external schema and the condition's transaction-aware replica writer."""
    shutil.copytree(source,output,ignore=shutil.ignore_patterns("bin","obj"))
    if native:
        if sdk_feed is None:
            raise ValueError("Supply the published native SDK feed")
        upgrade(output, sdk_feed, "38df5706", (HERE / "release.sha256").read_text().strip())
    project=output/"src/Fulfillment.Application"
    for name in ("CosmosRelay.cs","LineReplica.cs","CohesiveReplica.cs" if native else "ConventionalReplica.cs"):
        shutil.copyfile(HERE/name,project/name)
    subprocess.run(["git","apply",str(HERE/"transport.patch")],cwd=output,check=True)
    insert(project/"Program.cs","builder.Services.AddHostedService<WarehouseRelay>();",
           "builder.Services.AddSingleton(_ => CosmosRelay.Connect());\nbuilder.Services.AddHostedService<CosmosRelay>();")
    insert(project/"Fulfillment.Application.csproj","</Project>",'''<ItemGroup><PackageReference Include="Microsoft.Azure.Cosmos" Version="[3.62.0]" />
<PackageReference Include="Newtonsoft.Json" Version="[13.0.3]" /></ItemGroup></Project>''')
    migration=(HERE/"replica.sql").read_text()
    if native:
        migration+=(HERE/"native-replica.sql").read_text()
    (output/"cosmos.sql").write_text(migration)
    with TemporaryDirectory() as cache:
        subprocess.run(["dotnet","restore",str(project),"--force-evaluate","--packages",cache],cwd=output,check=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("arm",choices=("conventional","cohesive","cohesive-mcp"))
    parser.add_argument("--sdk-feed", type=Path)
    args=parser.parse_args()
    prepare(args.source.resolve(),args.output.resolve(),args.arm!="conventional", args.sdk_feed)
