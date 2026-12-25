"""Apply the current SDK's child constructor and provider batch observer to old checkpoints."""
import shutil
import sys
import tempfile
from pathlib import Path

from cohesive_evals.evidence import dump


def adapted(source, old, new):
    """Fail on fixture drift before modifying a single known anchor."""
    if source.count(old) != 1:
        raise ValueError(old)
    return source.replace(old, new)


def batches(source, inputs):
    """Recognize the explicit isolation level and verify each physical batch before splitting."""
    source = adapted(source, 'if (sql == "BEGIN") begins++;',
                     'if (sql == "BEGIN ISOLATION LEVEL READ COMMITTED") begins++;')
    marker = "    static string Parameter(string detail, int slot)"
    source = adapted(source, marker, inputs + marker)
    loop = "foreach (var (sql, detail) in await Statements(db, session))"
    return adapted(source, loop, """foreach (var statement in await Statements(db, session))
        foreach (var (sql, detail) in Inputs(statement.Sql, statement.Detail))""")


def score(name, directory, sdk, output):
    """Stage the original fixture privately. Keep oracle checks and negative controls intact."""
    import probe

    with tempfile.TemporaryDirectory(dir=None if name == "search" else directory.parent) as workspace:
        stage = Path(workspace).resolve()
        if name == "search":
            shutil.copy(directory.parent / "http_checks.py", stage)
            stage = stage / "model"
            stage.mkdir()
        for file in directory.iterdir():
            if file.is_file():
                shutil.copy(file, stage)
        probe.HERE = stage
        if name == "search":
            model = stage / "Search.lean"
            model.write_text(adapted(model.read_text(), "path% loadId, path% sequence⟩",
                                     "path% loadId, some (path% sequence), []⟩"))
            dump(output, probe.probe(sdk, stage))
            return
        bridge = stage / "Bridge.cs"
        source = bridge.read_text()
        path = directory.parent / "twelve/lean-rust/acquisition/Inputs.cs.inc"
        inputs = path.read_text()
        start = inputs.index("        string[] tables")
        end = inputs.index("        if (branches.Length")
        inputs = inputs[:start] + '''        string child = sql.Contains("FROM public.truncated_stops ") ? "truncated_stops" : "stops";
        string[] tables = branches.Length == 1 ? [child] : [child, "carriers"];
''' + inputs[end:]
        inputs = adapted(inputs, "tables.Length > 1 && i < 4", "i == 0")
        bridge.write_text(batches(source, inputs))
        probe.probe(sdk, output)


def twelve(directory, sdk, output):
    """Reuse the twelve-source batch observer with the default per-edge dependency strategy."""
    sys.path.insert(0, str(directory / "acquisition"))
    import qualify_batch

    run = qualify_batch.run
    source = run.bridge()
    inputs = (directory / "acquisition/Inputs.cs.inc").read_text()
    observer = batches(source, inputs)
    run.bridge = lambda: observer
    run.qualify(sdk, output)
