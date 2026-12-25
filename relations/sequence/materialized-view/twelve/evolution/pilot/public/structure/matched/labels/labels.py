"""Grade stage 16 against the existing isolated driver and hand-authored route oracles."""
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.runtime import capture
from evaluate import project, grade, checks, SDK
import visibility
from visibility import replace

HERE = Path(__file__).resolve().parent
EXTRA = visibility.EXTRA + tuple(f"EV-16-{i}" for i in range(1, 6))


def extend(work):
    """Add a nullable reference to both full stop images and the supplied SQL schema."""
    contract = work/"Contract.cs"
    text = replace(contract.read_text(), "bool RouteHidden = false",
                   "bool RouteHidden = false, string? DispatchLabelId = null")
    contract.write_text(text+"\npublic sealed record DispatchLabel(string Id, string Name);\n")
    path = work/"SchemaChanges.cs"
    path.write_text(replace(path.read_text(), "alter table dispatch_notes rename", """
        alter table stops add column dispatch_label_id text;
        create index on stops(dispatch_label_id,load_id);
        create table dispatch_labels(id text collate \\"C\\" primary key, name text not null);
        alter table dispatch_notes rename""".strip().replace("\n", " ")))


def evaluate(args, runs, slot):
    """Verify the sealed source before applying inherited checks, new checks and cold readback."""
    name, arm = slot["name"], slot["arm"]
    source = runs/name/"submission.cs"
    if read_json(source.parent/"receipt.json") != dict(name=name, source=sha(source)):
        raise ValueError(name)
    output = runs/"grades"/name
    output.mkdir(parents=True)
    with ExitStack() as stack:
        work = Path(stack.enter_context(TemporaryDirectory()))
        project(work, args.locked/(arm+"14")/"work", args.matrix, slot, source)
        visibility.extend(work)
        extend(work)
        visibility.fixture(work)
        path = work/"Program.cs"
        anchor = "    passed.Add(check);\n    Console.WriteLine"
        path.write_text(replace(path.read_text(), anchor, (HERE/"Labels.cs.txt").read_text()+anchor))
        images = {image:capture("docker","image","inspect",image,"--format","{{.Id}}")
                  for image in (grade.IMAGE,grade.MONGO,SDK)}
        outcome = grade.exercise(stack, work, args.locked/arm/"feed", output, arm, 7,
                                 extra_checks=tuple(checks(14)[11:])+EXTRA, reopen=True)
        dump(output/"grade.json",dict(name=name,source=sha(source),calibration=False,
                                      scorer=sha(path),images=images,**outcome))
        print(name,outcome["kind"],outcome.get("verdicts",{}).get("failed"),flush=True)
