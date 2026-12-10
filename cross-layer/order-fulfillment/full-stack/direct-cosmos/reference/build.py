"""Compose a development reference over an admitted warehouse export without touching the author snapshot."""
import argparse
from pathlib import Path
import shutil

HERE=Path(__file__).resolve().parent


def build(source, target, native):
    """Share transport and document decoding, and use each arm's own eligibility implementation."""
    shutil.copytree(source,target)
    app=target/"src/Fulfillment.Application"
    for name in ("Program.cs","Subscribers.cs","Documents.cs","Cohesive.cs" if native else "Conventional.cs"):
        shutil.copyfile(HERE/name,app/name)
    if native:
        # Keep the exact nested row types and expose them to the shared warehouse decoder.
        query=app/"PickList.cs"
        text=query.read_text()
        docs=app/"Documents.cs"
        rows=docs.read_text()
        for name in ("Ticket","Line","Stock"):
            anchor=f"    sealed record {name}("
            if text.count(anchor)!=1:
                raise ValueError("Changed inherited type: "+name)
            text=text.replace(anchor,f"    public sealed record {name}(")
            start=rows.index(f"public sealed record {name}(")
            rows=rows[:start]+rows[rows.index(";",start)+2:]
            rows=f"using {name} = Fulfillment.Application.PickList.{name};\n"+rows
        query.write_text(text)
        docs.write_text(rows)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("target",type=Path)
    parser.add_argument("arm",choices=("conventional","cohesive","cohesive-mcp"))
    args=parser.parse_args()
    build(args.source,args.target,args.arm!="conventional")
