"""Assemble a post-session review consumer alongside the frozen search consumer."""
import argparse
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "driver"))
from sdk_release import upgrade


def insert(path, anchor, replacement):
    """Apply one wiring change, rejecting a missing or duplicated source anchor."""
    source = path.read_text()
    if source.count(anchor) != 1:
        raise ValueError(f"Expected one {anchor!r} in {path.name}")
    path.write_text(source.replace(anchor, replacement))


def repair(work, arm, output, release):
    """Copy a frozen application, add the independent review worker and bind its query."""
    shutil.copytree(work, output, ignore=shutil.ignore_patterns("bin", "obj"))
    app = output / "src/Fulfillment.Application"
    native = arm != "conventional"
    if native:
        upgrade(output, release, "f49c3951", "78504bea53df3693e98c2f6f6e6cc8624a3a794807749f2c5408803d2cde5a39", "fbe3ad62b6eacf07f7f8d234d358f1d02a7f3053536657bfbc503c6bc0b0adde")
    insert(app / "WarehousePublication.cs", "SELECT active FROM pick_publication FOR UPDATE",
           "SELECT active FROM pick_publication WHERE NOT paused FOR UPDATE")
    insert(app / "Program.cs", "var app = builder.Build();", """builder.Services.AddSingleton<ReadReviews>(p => ReviewReader.Prepare(p.GetRequiredService<NpgsqlDataSource>()));
builder.Services.AddHostedService<ReviewService>();
var app = builder.Build();""")
    insert(app / "Program.cs", "WarehousePublication.Map(app);", "WarehousePublication.Map(app);\nReviewService.Map(app);")
    source = HERE / "repairs"
    shutil.copyfile(source / "ReviewService.cs", app / "ReviewService.cs")
    shutil.copyfile(source / ("CohesiveReader.cs" if native else "ConventionalReader.cs"), app / "ReviewReader.cs")
    shutil.copyfile(source / "reviews.sql", output / "review.sql")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("arm", choices=("conventional", "cohesive", "cohesive-mcp"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--release", type=Path)
    args = parser.parse_args()
    repair(args.work.resolve(), args.arm, args.output.resolve(), args.release)
