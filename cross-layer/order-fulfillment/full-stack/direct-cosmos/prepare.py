"""Stage extracted warehouse apps, inherited stores and a host-only relation exporter for isolated sessions."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / folder) for folder in ("driver", "mcp")]
from participant import files, stage_packages
from mounts import configure

PROJECT = Path("src/Fulfillment.Application")


def digest(file):
    """Hash a fixture or release archive before admitting it."""
    return hashlib.sha256(file.read_bytes()).hexdigest()


def project(work, feed, native, version):
    """Restore once, then stage only dependencies in the project's lockfile for the offline container."""
    base = HERE / "starter"
    app = work / PROJECT
    shutil.copytree(base / ("cohesive" if native else "conventional"), app)
    for item in base.iterdir():
        if item.is_file():
            shutil.copyfile(item, (app if item.suffix == ".cs" else work) / item.name)
    refs = {"Confluent.Kafka":"2.8.0", "Microsoft.Azure.Cosmos":"3.62.0", "Newtonsoft.Json":"13.0.3",
            "Elastic.Clients.Elasticsearch":"8.19.13"}
    if native:
        refs.update({key:version for key in ("Cohesive.Adapters.Elastic", "Cohesive.Relations",
                                            "Cohesive.Simulation.Assurance")})
    packages = [f'    <PackageReference Include="{name}" Version="[{pin}]" />' for name, pin in refs.items()]
    (app / "Fulfillment.Application.csproj").write_text("\n".join([
        '<Project Sdk="Microsoft.NET.Sdk.Web">', '  <ItemGroup>', *packages, '  </ItemGroup>', '</Project>', '']))
    subprocess.run(["dotnet","restore",PROJECT,"-s",feed,"-s",Path.home()/".nuget/packages"],cwd=work,check=True)
    shutil.rmtree(app / "obj")
    (work / "packages").mkdir()
    stage_packages(app / "packages.lock.json",feed,Path.home()/".nuget/packages",work/"packages")
    (work/"NuGet.config").write_text('<configuration><packageSources><clear/><add key="offline" value="packages"/></packageSources></configuration>')


def checkpoint(arm, work):
    """Carry the matching snapshots and migrate the three stock records and six historical reviews."""
    old = HERE.parent / "cosmos-source/evidence" / arm
    facts = json.loads((old / "checkpoint.json").read_text())
    out = HERE / "evidence" / arm
    out.mkdir(parents=True,exist_ok=True)
    for name, key in (("broker.json","brokerSha256"),("search.tar.gz","searchSha256"),("cosmos.json.gz","cosmosSha256")):
        if digest(old/name) != facts[key]:
            raise ValueError("Inherited store mismatch " + name)
        shutil.copyfile(old/name,out/name)
    carried = json.loads((work/"carried.json").read_text())
    docs = json.loads(gzip.decompress((out/"cosmos.json.gz").read_bytes()))
    for stock in carried["stock"]:
        site = stock["location"]
        docs.append(dict(id=f"stock:{site}:{stock['sku']}", partitionKey="independent" if site=="H" else "dispatch",
                         kind="stock", body=stock))
    for review in carried["reviews"]:
        docs.append(dict(id="review:"+review["id"],partitionKey="dispatch",kind="review",body=review))
    archive = out/"cosmos.json.gz"
    archive.write_bytes(gzip.compress(json.dumps(docs).encode(),mtime=0))
    checkpoint = dict(arm=arm,postgresRetired=True,source=files(work),cosmosSha256=digest(archive),
                      searchSha256=facts["searchSha256"],brokerSha256=facts["brokerSha256"],brokerTopic=facts["brokerTopic"])
    (out/"checkpoint.json").write_text(json.dumps(checkpoint,indent=2)+"\n")


def prepare(roots,feed):
    """Match both native exports byte for byte and provision semantic tools outside the author mounts."""
    manifest = json.loads((HERE/"dependency-manifest.json").read_text())
    for item in manifest["packages"]:
        if digest(feed/item["file"]) != item["sha256"]:
            raise ValueError("SDK package mismatch " + item["file"])
    for arm in ("conventional","cohesive","cohesive-mcp"):
        work = roots / arm / "work"
        if arm=="cohesive-mcp":
            shutil.copytree(roots/"cohesive/work",work)
        else:
            project(work,feed,arm=="cohesive",manifest["packageVersion"])
        checkpoint(arm,work)
    template = roots/"template"
    shutil.copytree(roots/"cohesive/work",template)
    shutil.copytree(HERE/"Development",template/"Development")
    shutil.copyfile(HERE/"dependency-manifest.json",template/"dependency-manifest.json")
    shutil.copyfile(HERE.parent/"mcp/DEVELOPMENT.md",template/"DEVELOPMENT.md")
    for name in ("Cohesive.Semantics","Cohesive.Transitions"):
        for file in feed.glob(name+".0.*.nupkg"):
            shutil.copyfile(file,template/"packages"/file.name)
    subprocess.run(["dotnet","restore","Development","-s",feed,"-s",Path.home()/".nuget/packages"],cwd=template,check=True)
    configure(roots,feed)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots",type=Path)
    parser.add_argument("feed",type=Path)
    args=parser.parse_args()
    prepare(args.roots.resolve(),args.feed.resolve())
