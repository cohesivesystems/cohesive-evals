"""Extend the pinned stage 14 project with independently expected dispatch manifests."""
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.runtime import capture
from evaluate import project, grade, checks, SDK

HERE = Path(__file__).resolve().parent
EXTRA = tuple(f"EV-15-{i}" for i in range(1,5))


def replace(text, old, new):
    """Fail closed if an inherited fixture anchor changes."""
    if text.count(old) != 1:
        raise ValueError(old)
    return text.replace(old, new)


def extend(work):
    """Install the same source schema and full change image in author and grading projects."""
    contract = work/"Contract.cs"
    contract.write_text(replace(contract.read_text(), "bool Cancelled = false",
                                "bool Cancelled = false, bool RouteHidden = false"))
    schema = work/"SchemaChanges.cs"
    schema.write_text(replace(schema.read_text(), "column cancelled boolean not null default false",
                              "column cancelled boolean not null default false, add column route_hidden boolean not null default false"))


def fixture(work):
    """Align legacy route fixtures, then let each output assert a different list of visits."""
    path = work/"Program.cs"
    text = path.read_text()
    # Before divergence, dispatch visibility tracked cancellation in all route cases.
    for old, new in [
        ("('d','D',1,'X',true);", "('d','D',1,'X',true); update stops set route_hidden=true where id='d';"),
        ("await Sql(\"update stops set cancelled=true where id='s'\");\n    Stops(\"C\");",
         "await Sql(\"update stops set cancelled=true,route_hidden=true where id='s'\");\n    Stops(\"C\");"),
        ("await Both(nowC,nowC with { Cancelled = true }", "await Both(nowC,nowC with { Cancelled = true, RouteHidden = true }"),
        ("async Task VerifyRoutes()", "Dictionary<string,Visit[]>? manifestStops = null;\n    async Task VerifyRoutes()"),
        ("value.CustomerName,value.Stops);", "value.CustomerName,manifestStops?[key] ?? value.Stops);"),
        ("    passed.Add(check);\n    Console.WriteLine", (HERE/"Visibility.cs.txt").read_text()+"\n    passed.Add(check);\n    Console.WriteLine")]:
        text = replace(text, old, new)
    path.write_text(text)


def evaluate(root, matrix, runs, entry, output):
    """Run the original driver with four additional checks and the unchanged cold reader."""
    name, arm = entry["name"], entry["arm"]
    source = runs/name/"submission.cs"
    if read_json(source.parent/"receipt.json") != dict(name=name, source=sha(source)):
        raise ValueError(name)
    output.mkdir(parents=True)
    with ExitStack() as stack:
        work = Path(stack.enter_context(TemporaryDirectory()))
        project(work, root/(arm+"14")/"work", matrix, entry, source)
        extend(work)
        fixture(work)
        images = {image:capture("docker","image","inspect",image,"--format","{{.Id}}")
                  for image in (grade.IMAGE,grade.MONGO,SDK)}
        outcome = grade.exercise(stack, work, root/arm/"feed", output, arm, 7,
                                 extra_checks=tuple(checks(14)[11:])+EXTRA, reopen=True)
        dump(output/"grade.json",dict(name=name,source=sha(source),calibration=False,
                                      scorer=sha(work/"Program.cs"),images=images,**outcome))
        print(name,outcome["kind"],outcome.get("verdicts",{}).get("failed"),flush=True)
