"""Exercise C# and physical-name classification on small, independent syntax fixtures."""
import json
from pathlib import Path
import subprocess
import tempfile


def check():
    """Require domain, wiring, mixed SQL and pure infrastructure counts to remain distinct."""
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "Sample.cs"
        file.write_text('''class Example {
    // select * from stops
    object Read(Stop? item) => items.Select(x => x.Id);
    object Register() => tables.Input<Stop>("stops");
    object Query() => Command($"select * from account_managers where id={id}");
    object Value() => (row.GetString(0), row[1], doc["label"]);
    object Count(int n) => n > 1 ? n : 1;
}''')
        pairs = Path(folder) / "pairs"
        pairs.write_text(f"{file}\t{file}\n")
        result = json.loads(subprocess.check_output(["dotnet", "run", "--no-build", "--", pairs]))
        counts = result["counts"]
        assert counts == dict(sloc=7, domain_sloc=1, wiring_sloc=1, infra_sloc=2, tangled_sloc=1,
                              cognitive=1, query_lines=1, positional_reads=3, entity_sites=2), counts
        assert result["members"][2]["Entities"] == ["AccountManager"]
        assert not result["added"] and not result["dropped"] and not result["edited"]


if __name__ == "__main__":
    check()
