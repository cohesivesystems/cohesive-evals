"""Build SQL and typed-query replays on the original participants without changing their frozen submissions."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"driver"))
from sdk_release import upgrade


def replace(path,before,after):
    """Stop when a required source wiring point differs from the frozen application."""
    source=path.read_text()
    if source.count(before)!=1:
        raise ValueError(f"Missing or repeated anchor in {path.name}")
    path.write_text(source.replace(before,after))


def repair(work,arm,out,feed):
    """Reproduce the successful SQL on conventional, and use three typed readers at a shared snapshot on native."""
    shutil.copytree(work,out,ignore=shutil.ignore_patterns("bin","obj"))
    app=out/"src/Fulfillment.Application"
    program=app/"Program.cs"
    if arm=="conventional":
        patch=(HERE/"evidence/cohesive/session/submission.patch").read_text()
        for name in ("src/Fulfillment.Application/DailyFulfillment.cs","warehouse-report-indexes.sql"):
            subprocess.run(["git","apply","--include",name,"-p1","-"],input=patch,cwd=out,text=True,check=True)
        replace(program,"ReviewService.Map(app);","ReviewService.Map(app);\nDailyFulfillment.Map(app);")
        return
    upgrade(out,feed,"5864f61c","207f595825037a7b0454db8eb7b32f7c01ef261a537d6d96d6b333589bd1f621","b49a95a680037338c50f9ee395c503722d778f59732fc0555a2cd6b812594da8")
    project=app/"Fulfillment.Application.csproj"
    replace(project,"</Project>",'<ItemGroup><RuntimeHostConfigurationOption Include="Npgsql.DisableDateTimeInfinityConversions" Value="true"/></ItemGroup></Project>')
    if (app/"DailyFulfillment.cs").exists():
        replace(program,"DailyFulfillment.Map(app);","TypedDailyReport.Map(app);")
        (app/"DailyFulfillment.cs").unlink()
    else:
        replace(program,"ReviewService.Map(app);","ReviewService.Map(app);\nTypedDailyReport.Map(app);")
    shutil.copyfile(HERE/"repairs/TypedDailyReport.cs",app/"TypedDailyReport.cs")
    shutil.copyfile(HERE/"repairs/report.sql",out/"report.sql")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work",type=Path)
    parser.add_argument("arm",choices=("conventional","cohesive","cohesive-mcp"))
    parser.add_argument("output",type=Path)
    parser.add_argument("--feed",type=Path)
    args=parser.parse_args()
    repair(args.work.resolve(),args.arm,args.output.resolve(),args.feed)
