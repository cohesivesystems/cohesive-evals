"""Run participant suites separately from live grades, optionally isolating the 201 status mismatch."""
import argparse
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "publication-context-375"))
from participant_tests import replay


def verify(root, trial, diagnostic):
    """Preserve submissions and require the exact expected number of diagnostic substitutions."""
    if not diagnostic:
        return replay(root, trial, pass_dll=trial == "3")
    if trial not in ("3", "4"):
        raise ValueError("Only trials 3 and 4 use the incorrect success status")
    relative = Path("runs") / f"gpt-6.2-sol-publication-telemetry-{trial}-cohesive-mcp" / "work"
    with tempfile.TemporaryDirectory(dir=root) as folder:
        copy = Path(folder)
        (copy / "stages").symlink_to(root / "stages", target_is_directory=True)
        shutil.copytree(root / relative, copy / relative)
        path, = (copy / relative / "tests").glob("*/Program.cs")
        code = path.read_text()
        if code.count("Item2 == 200") != {"3": 2, "4": 1}[trial] or code.count("503, 503, 200") != 1:
            raise ValueError("Unexpected assertion drift")
        path.write_text(code.replace("Item2 == 200", "Item2 == 201").replace("503, 503, 200", "503, 503, 201"))
        return replay(copy, trial, pass_dll=trial == "3")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("trial", choices=list("12345"))
    parser.add_argument("--diagnostic", action="store_true")
    options = parser.parse_args()
    result = verify(options.root.resolve(), options.trial, options.diagnostic)
    print(result.stdout, result.stderr)
    sys.exit(result.returncode)
