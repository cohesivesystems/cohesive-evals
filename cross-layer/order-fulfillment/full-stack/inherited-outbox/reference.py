"""Bind the prior review application to the inherited feed while preserving producer and index ownership."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "reassignment"))
from repair import insert


def prepare(source, output, arm):
    """Assemble a post-session reference from a qualified checkpoint and the shared subscriber code."""
    shutil.copytree(source, output, ignore=shutil.ignore_patterns("bin", "obj"))
    app = output / "src/Fulfillment.Application"
    shared = HERE.parent / "reassignment/repairs"
    insert(app / "WarehousePublication.cs", "SELECT active FROM pick_publication FOR UPDATE",
           "SELECT active FROM pick_publication WHERE NOT paused FOR UPDATE")
    insert(app / "Program.cs", "var app = builder.Build();", """builder.Services.AddSingleton<ReadReviews>(p => ReviewReader.Prepare(p.GetRequiredService<NpgsqlDataSource>()));
builder.Services.AddHostedService<ReviewService>();
var app = builder.Build();""")
    insert(app / "Program.cs", "WarehousePublication.Map(app);", "WarehousePublication.Map(app);\nReviewService.Map(app);")
    reader = "ConventionalReader.cs" if arm == "conventional" else "CohesiveReader.cs"
    shutil.copyfile(shared / reader, app / "ReviewReader.cs")
    shutil.copyfile(shared / "ReviewService.cs", app / "ReviewService.cs")
    subprocess.run(["git", "apply", str(HERE / "review-consumer.patch")], cwd=output, check=True)
    shutil.copyfile(HERE / "reviews.sql", output / "review.sql")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("arm", choices=("conventional", "cohesive", "cohesive-mcp"))
    args = parser.parse_args()
    prepare(args.source.resolve(), args.output.resolve(), args.arm)
