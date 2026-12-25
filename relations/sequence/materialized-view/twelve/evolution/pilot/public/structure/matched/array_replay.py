"""Check a bounded alias lookup over parallel before/after arrays outside primary scoring."""
import argparse
from pathlib import Path

from pair_replay import check_probe, replay_checked

QUERY = ("select distinct p.facility_id from unnest($1::text[], $2::text[]) p(customer_id,facility_id) "
         "join customers c on c.id=p.customer_id where exists ( select 1 from stops s join loads l on "
         "l.id=s.load_id where s.facility_id=p.facility_id and l.customer_id=p.customer_id and not s.cancelled )")


def observe(work):
    """Allow only this exact DISTINCT projection from one or two aligned change pairs."""
    path = work / "Probe.cs"
    source = path.read_text()
    marker = "        // A key array can drive an owner search."
    if source.count(marker) != 1:
        raise ValueError("Changed probe")
    code = r'''
        if (Regex.Replace(sql.Trim(), @"\s+", " ") == """QUERY""" &&
            values is [string[] customers, string[] facilities] &&
            customers.Length is 1 or 2 && customers.Length == facilities.Length &&
            customers.All(x => !string.IsNullOrEmpty(x)) && facilities.All(x => !string.IsNullOrEmpty(x)))
            return;
'''.replace("QUERY", QUERY)
    path.write_text(source.replace(marker, code + marker))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("matrix", type=Path)
    args = parser.parse_args()
    extra = '''
const string lookup = """QUERY""";
string[] one = ["a"], two = ["a","b"], three = ["a","b","c"];
foreach (var keys in new[] {one, two})
{
    Observe(lookup, keys, keys);
    Check(probe.Unknown.Count == 0 && probe.Roots.Count == 0 && probe.ReverseLimits.Count == 0, "bounded pairs");
}
foreach (var (left, right) in new[] {(one,two), (three,three), (new[] {""},one),
                                    (Array.Empty<string>(),Array.Empty<string>())})
{
    Observe(lookup, left, right);
    Check(probe.Unknown.Count == 1, "invalid pairs");
}
Observe(lookup.Replace("distinct ", ""), one, one);
Check(probe.Unknown.Count == 1, "unexpected projection");
Observe(lookup.Replace("not s.cancelled", "true"), one, one);
Check(probe.Unknown.Count == 1, "missing filter");
'''.replace("QUERY", QUERY)
    digest = check_probe(args.matrix.resolve(), observe, extra)
    replay_checked(args.base.resolve(), args.matrix.resolve(), "gpt-Conventional-matched-12-4", digest, observe)
