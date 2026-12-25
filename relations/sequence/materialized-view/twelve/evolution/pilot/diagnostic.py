"""Replay exact alternate SQL encodings in a separate sandbox. Never replace original grades."""
import argparse
from pathlib import Path

from evaluate import evaluate
from turn import verify
from cohesive_evals.evidence import read_json

EXTRA = """
            // Normalize JSON records to the same two arrays checked by the original pair assertion.
            if (text.Contains("from facility_aliases ") && text.Contains("jsonb_to_recordset($1::jsonb)") &&
                values is [string json])
            {
                using var document = System.Text.Json.JsonDocument.Parse(json);
                var pairs = document.RootElement.EnumerateArray().ToArray();
                values = [pairs.Select(p => p.GetProperty("customer_id").GetString()).ToArray(),
                          pairs.Select(p => p.GetProperty("facility_id").GetString()).ToArray()];
            }
            // A flattened, alternating pair array is a reverse lookup, not an owner hydration.
            if (values is [string[] keys, string, int bound] && keys.Length % 2 == 0 &&
                text.Contains("generate_series(1, cardinality($1::text[]), 2)") &&
                text.Contains("join loads ") && text.Contains("join stops ") &&
                text.EndsWith("where id>$2 order by id limit $3"))
            {
                ReverseLimits.Add(bound);
                return;
            }
"""


def observe(work):
    """Apply the diagnostic to the temporary driver observer, leaving fixture expectations intact."""
    probe = work / "Probe.cs"
    original = probe.read_text()
    marker = '            if (text.StartsWith("select "))\n                Queries.Add'
    if original.count(marker) != 1:
        raise ValueError("Unknown driver observer")
    # A standalone bounded assignment SELECT ends at the limit without a subquery parenthesis.
    literal = 'text.Contains("limit 101)")'
    if original.count(literal) != 1:
        raise ValueError("Unknown assignment observer")
    replacement = literal + ' || text.EndsWith("limit 101")'
    probe.write_text(original.replace(marker, EXTRA + marker).replace(literal, replacement))


def observe_reverse_arrays(work):
    """Distinguish bounded array reverse scans from bulk root hydration in residual unknowns."""
    observe(work)
    probe = work / "Probe.cs"
    marker = "            if (values.FirstOrDefault() is string[] ids)"
    text = probe.read_text()
    if text.count(marker) != 1:
        raise ValueError("Unknown bulk query observer")
    reverse = r"""
            if (values is [string[], string, int limitRows, ..] &&
                text.StartsWith("select ") && text.Contains("unnest($1::text[]") &&
                text.Contains("join customers ") && text.Contains("join loads ") &&
                Regex.IsMatch(text, @"(?:l\.id|s\.load_id|root) *> *\$2\b") &&
                Regex.IsMatch(text, @"order by (?:l\.id|s\.load_id|root) limit \$3$"))
            {
                ReverseLimits.Add(limitRows);
                return;
            }
"""
    # Quote stripping and lowercasing in Probe normalize an explicit C collation to "collate c".
    order = 'text.EndsWith("order by root limit $2")'
    if text.count(order) != 1:
        raise ValueError("Unknown outer cursor observer")
    text = text.replace(order, '(' + order + ' || text.EndsWith("order by root collate c limit $2"))')
    probe.write_text(text.replace(marker, reverse + marker))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("names", nargs="*")
    parser.add_argument("--arrays", action="store_true")
    args = parser.parse_args()
    root = args.base.resolve()
    entries = {e["name"]: e for e in verify(root / "locked")["schedule"]}
    for name in args.names or entries:
        # Replay both arms from the first stage affected by the observer change.
        output = root / ("arrays" if args.arrays else "replay") / name
        if args.arrays:
            previous = root / "replay" / name / "grade.json"
            if not previous.exists() or read_json(previous)["kind"] != "unsupported":
                continue
        if entries[name]["stage"] < 10 or (output / "grade.json").exists():
            continue
        if (root / "grades" / name / "grade.json").exists():
            evaluate(root / "locked", args.matrix, root / "live", entries[name], output,
                     observer=observe_reverse_arrays if args.arrays else observe)
