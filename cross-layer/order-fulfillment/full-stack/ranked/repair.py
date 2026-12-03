"""Build the explicitly post-session typed relation on an independent copy of a native submission."""
import argparse
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"driver"))
from sdk_release import upgrade


def repair(work, feed, output):
    """Apply the verified SDK, typed reader and one endpoint registration to a new output directory."""
    shutil.copytree(work,output,ignore=shutil.ignore_patterns("bin","obj"))
    upgrade(output,feed,"75fecb77","edb808a09faae4271ec491633e62e73f8d7d084fca91c59acca3cce9e35af92b","8cdf9e24b59a16dceec3dcba301b0f1fde59806c28f969b2752b46475f346880")
    app = output/"src/Fulfillment.Application"
    shutil.copyfile(HERE/"repairs/PickList.cs",app/"PickList.cs")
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
    args = parser.parse_args()
    repair(args.work.resolve(),args.feed.resolve(),args.output.resolve())
