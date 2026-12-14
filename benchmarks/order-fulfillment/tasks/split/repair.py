"""Reproduce the split-ticket reference using the condition's original ranking implementation and search worker."""
import argparse
from pathlib import Path
import shutil

HERE=Path(__file__).resolve().parent
REPAIRS=HERE/"repairs"


def change(path,old,new):
    """Require a single source anchor to keep each reference tied to its qualified predecessor."""
    source=path.read_text()
    if source.count(old)!=1:
        raise ValueError(f"Expected one {old!r} anchor in {path}")
    path.write_text(source.replace(old,new))


def repair(work,arm,output):
    """Apply the native relation or conventional SQL and retain the existing indexed publication path."""
    shutil.copytree(work,output,ignore=shutil.ignore_patterns("bin","obj"))
    app=output/"src/Fulfillment.Application"
    allocation_file, mapping = ("Allocations.cs", "Allocations.Map") if arm=="conventional" else ("CohesiveAllocations.cs", "PickList.MapAllocations")
    shutil.copyfile(REPAIRS/allocation_file,app/"Allocations.cs")
    change(app/"Program.cs","WarehousePublication.Map(app);",mapping+"(app);\nWarehousePublication.Map(app);")
    migration=(REPAIRS/"maintenance.sql").read_text()
    if arm=="conventional":
        path=app/"OrderStore.cs"
        s=path.read_text()
        a=s.index("            WITH demand AS")
        b=s.index('            """);',a)
        q="\n".join("            "+line for line in (REPAIRS/"conventional.sql").read_text().splitlines())
        path.write_text(s[:a]+q+"\n"+s[b:])
    else:
        path=app/"PickList.cs"
        change(path,"public static class PickList","public static partial class PickList")
        change(path,"string Sku, decimal Quantity);","string Sku, decimal Quantity, string Location);")
        change(path,'t.Location == location.Value && t.Status == "Packed"','t.Status == "Packed"')
        change(path,'complete.Join(lines,','complete.Join(lines.Where(l => l.Location == location.Value),')
        change(path,"t.Priority, t.Location, t.Remaining, l.Sku","t.Priority, l.Location, t.Remaining, l.Sku")
        change(path,".Column(x => x.Sku,text).Column(x => x.Quantity,units)",".Column(x => x.Sku,text).Column(x => x.Location,text).Column(x => x.Quantity,units)")
        migration+=(REPAIRS/"line-mapping.sql").read_text()
    (output/"split-migration.sql").write_text(migration)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work",type=Path)
    parser.add_argument("arm",choices=("conventional","cohesive","cohesive-mcp"))
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    repair(args.work.resolve(),args.arm,args.output.resolve())
