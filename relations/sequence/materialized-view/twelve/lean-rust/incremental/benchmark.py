"""Run the frozen twelve-input protocol with a resident provider session."""
import argparse
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import sha

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
SDK = "b5b5881e2d21dbcf0c2d41bf54a5dbfe8b00fcfe"


def prepare(repo, out):
    """Build both SDK profiles with this worker, leaving the baseline pins intact."""
    with (patch.object(batch.routes, "SDK", SDK), patch.object(batch.routes.release, "HERE", HERE)):
        batch.routes.prepare(repo, out)


def qualify(mode, out):
    """Require the same CLI recovery, input routes, pages and negative controls."""
    inputs = batch.run.inputs()
    inputs[str(Path(__file__).resolve().relative_to(BASE.parents[4]))] = sha(Path(__file__))
    # Preserve the one-transaction check and require the explicit isolation
    # clause now supplied directly to SQLx begin_with on every change.
    bridge = batch.run.replace(batch.observer(mode), 'if (sql == "BEGIN") begins++;',
                               '''if (sql.StartsWith("BEGIN"))
                {
                    if (sql != "BEGIN ISOLATION LEVEL READ COMMITTED")
                        throw new Mismatch("wrong isolation");
                    begins++;
                }''')
    with (patch.object(batch, "SDK", SDK), patch.object(batch.run, "inputs", return_value=inputs),
          patch.object(batch, "observer", return_value=bridge)):
        batch.qualify(mode, out)


def compare(mode, out):
    """Stage the new worker pin and original scorer, then run all three arms unchanged."""
    target = out if mode == "indexed" else out / mode
    inputs = measure.sources()
    del inputs["lean-rust/resident.rs"]
    for path in (HERE / "resident.rs", Path(__file__).resolve()):
        inputs[str(path.relative_to(BASE.parent))] = sha(path)
    # Keep the historical measurement script and all its checked-in hashes
    # reproducible. Its local file reads need just these three inputs.
    with TemporaryDirectory() as temp:
        staged = Path(temp)
        for source in (BASE / "report.json", BASE / "Resident.cs", HERE / "resident.rs"):
            shutil.copy(source, staged)
        with patch.object(measure, "HERE", staged), patch.object(measure, "sources", return_value=inputs):
            measure.measure(out / "csharp", out / "release", target / "checked", target / "timed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("build", "qualify", "measure"))
    parser.add_argument("repo", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", choices=("indexed", "grouped"), default="indexed")
    args = parser.parse_args()
    output = args.output.resolve()
    # The two frozen drivers import different generations of the scorer by name.
    if args.step == "measure":
        sys.path.insert(0, str(BASE))
        import measure
    else:
        sys.path.insert(0, str(BASE / "acquisition"))
        import qualify_batch as batch
    if args.step == "build":
        prepare(args.repo.resolve(), output)
    elif args.step == "qualify":
        qualify(args.mode, output)
    else:
        compare(args.mode, output)
