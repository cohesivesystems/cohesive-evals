"""Bind the conventional author's trigger or reuse the prior reviewed Cohesive incremental publication."""
import argparse
from pathlib import Path
import shutil
import subprocess

HERE=Path(__file__).resolve().parent


def repair(work,arm,out):
    """Keep the carried application and complete the lifecycle-to-publication wiring for this condition."""
    shutil.copytree(work,out,ignore=shutil.ignore_patterns("bin","obj"))
    patch=HERE/"evidence/conventional/session/submission.patch" if arm=="conventional" else HERE.parent/"shippable/host.patch"
    subprocess.run(["git","apply","--no-index",str(patch)],cwd=out,check=True)
    if arm=="conventional":
        p=out/"src/Fulfillment.Application/Program.cs"
        s=p.read_text().replace("var app = builder.Build();","builder.Services.AddSingleton<ShippableStore>();\nvar app = builder.Build();")
        anchor="await app.Services.GetRequiredService<IFulfillmentBackend>().Initialize();"
        assert s.count(anchor)==1
        s=s.replace(anchor,anchor+"""
var shippable = app.Services.GetRequiredService<ShippableStore>();
var resync = args.SequenceEqual(["--resync-shippable"]);
await shippable.Initialize(resync);
if (resync) return;
app.MapGet("/orders/{id}/shippable", async (string id, CancellationToken ct) =>
    await shippable.Get(id,ct) is { } value ? Results.Ok(value) : Results.NotFound());
""")
        p.write_text(s)
    else:
        p=out/"src/Fulfillment.Application/FulfillmentBackend.cs"
        original='new() { ScheduleName = "shippable" }'
        configured='new() { ScheduleName = "shippable", ConfigureStorage = options => options with { Replication = new(readInactivityTimeout: TimeSpan.FromMilliseconds(150)) } }'
        if p.read_text().count(original)!=1:
            raise ValueError("Unexpected rooted projection binding")
        p.write_text(p.read_text().replace(original,configured))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work",type=Path)
    parser.add_argument("arm")
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    repair(args.work.resolve(),args.arm,args.out.resolve())
