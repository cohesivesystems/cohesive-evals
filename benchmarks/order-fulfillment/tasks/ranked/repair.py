"""Build the explicitly post-session typed relation on an independent copy of a native submission."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"driver"))
from sdk_release import upgrade


GROUPED_MANIFEST = "ad945d389bf8093bc1a7226e61c09b79e30a9a0ec5a4fd57674cfa4f3a30b8ab"


def repair(work, feed, output, *, grouped=False):
    """Apply the verified SDK, typed reader and one endpoint registration to a new output directory."""
    shutil.copytree(work,output,ignore=shutil.ignore_patterns("bin","obj"))
    if grouped:
        upgrade(output, feed, "287ed6fb", GROUPED_MANIFEST)
    else:
        upgrade(output, feed, "75fecb77", "edb808a09faae4271ec491633e62e73f8d7d084fca91c59acca3cce9e35af92b",
                "8cdf9e24b59a16dceec3dcba301b0f1fde59806c28f969b2752b46475f346880")
    app = output/"src/Fulfillment.Application"
    shutil.copyfile(HERE/"repairs/PickList.cs",app/"PickList.cs")
    if grouped:
        subprocess.run(["git", "apply", "--no-index", str(HERE / "audit/grouped-sums.patch")], cwd=output, check=True)
    entry = app/"Program.cs"
    anchor = "HostSetup.Configure(app);"
    text = entry.read_text()
    if text.count(anchor) != 1:
        raise ValueError("Expected one host setup registration")
    entry.write_text(text.replace(anchor,anchor+"\napp.MapPickList();"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("work","feed","output"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--grouped", action="store_true", help="Replay grouped sums from the 287ed6fb cancellation checkpoint")
    args = parser.parse_args()
    repair(args.work.resolve(),args.feed.resolve(),args.output.resolve(), grouped=args.grouped)
