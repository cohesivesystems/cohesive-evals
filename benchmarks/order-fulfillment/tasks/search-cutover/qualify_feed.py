"""Cold-restore the declared official client and native adapter from each offered participant feed."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"driver"))
from grade_release import compiled_host, command


def verify(root,arm):
    """Build a separate probe referencing the offered packages, leaving frozen candidate source untouched."""
    native=arm!="conventional"
    with compiled_host(root/arm/"work") as (host,build):
        build.check_returncode()
        references='<PackageReference Include="Elastic.Clients.Elasticsearch" Version="[8.19.13]"/>'
        if native:
            references+='<PackageReference Include="Cohesive.Adapters.Elastic" Version="[0.1.0-eval.e8c90c47]"/>'
        project=f'<Project Sdk="Microsoft.NET.Sdk.Web"><PropertyGroup><OutputType>Library</OutputType></PropertyGroup><ItemGroup>{references}</ItemGroup></Project>'
        command(host,"sh","-ec",'mkdir Probe && printf "%s" "$1" >Probe/Probe.csproj',"sh",project)
        result=command(host,"dotnet","build","Probe","-m:1",check=False)
        if result.returncode:
            raise RuntimeError(result.stdout+result.stderr)
    return dict(officialClient="8.19.13",nativeAdapter="0.1.0-eval.e8c90c47" if native else None,offlineBuild=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    result={a:verify(args.root.resolve(),a) for a in ("conventional","cohesive","cohesive-mcp")}
    args.output.write_text(json.dumps(result,indent=2)+"\n")
