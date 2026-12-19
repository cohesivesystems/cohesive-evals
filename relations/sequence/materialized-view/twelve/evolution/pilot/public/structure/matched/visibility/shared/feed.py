"""Install only the two new Relations artifacts and qualify shared previews offline."""
import argparse
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from qualify_visibility import adapt, base
from turn import verify, SDK
from visibility import extend


def prepare(args):
    """Preserve both trusted stage 14 projects and the conventional feed byte for byte."""
    verify(args.prior)
    for key in ("Conventional","Cohesive","Conventional14","Cohesive14"):
        shutil.copytree(args.prior/key,args.output/key)
    feed = args.output/"Cohesive/feed"
    for suffix in ("dll","xml"):
        artifact = args.bin/("Cohesive.Relations."+suffix)
        shutil.copyfile(artifact,feed/"lib"/artifact.name)
    with TemporaryDirectory(dir=args.output.parent) as folder:
        work = Path(folder)
        shutil.copytree(args.output/"Cohesive14/work",work,dirs_exist_ok=True)
        extend(work)
        source = base(args.matched,dict(arm="Cohesive",trial=1))
        (work/"Search.cs").write_text(adapt(source.read_text(),"Cohesive"))
        shutil.copyfile(Path(__file__).with_name("Shared.cs.txt"),work/"Program.cs")
        project = work/"Search.csproj"
        project.write_text(project.read_text().replace("<PropertyGroup>","<PropertyGroup><OutputType>Exe</OutputType>"))
        subprocess.run(["docker","run","--rm","--network","none","-v",f"{feed}:/feed:ro",
                        "-v",f"{work}:/work","-w","/work",SDK,"dotnet","run","-c","Release"],check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matched","prior","bin","output"):
        parser.add_argument(key,type=lambda p: Path(p).resolve())
    prepare(parser.parse_args())
