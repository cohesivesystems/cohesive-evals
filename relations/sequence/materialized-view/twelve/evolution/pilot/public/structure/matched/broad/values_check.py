"""Check a reverse query using two fixed pairs from one flattened parameter."""
import argparse
from pathlib import Path

from pair_replay import check_probe, replay_checked

QUERY = ("select distinct l.id from (values (($1::text[])[1],($1::text[])[2]), "
         "(($1::text[])[3],($1::text[])[4])) as pair(customer_id,facility_id) "
         "join customers c on c.id=pair.customer_id join loads l on l.customer_id=c.id "
         "join stops s on s.load_id=l.id and s.facility_id=pair.facility_id "
         "where l.id>$2 order by l.id limit $3")


def observe(work):
    """Classify only the exact ordered SQL with one or two complete pairs and a signed limit."""
    path = work / "Probe.cs"
    source = path.read_text()
    marker = "        switch (values)"
    if source.count(marker) != 1:
        raise ValueError("Changed observer")
    code = '''
        if (text == """QUERY""" && values is [string[] pairs, string, int bound] &&
            pairs.Length is 2 or 4 && OrderedPage(text, 2, 3))
        {
            ReverseLimits.Add(bound);
            return;
        }
'''.replace("QUERY", QUERY)
    path.write_text(source.replace(marker, code + marker))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("matrix", type=Path)
    args = parser.parse_args()
    extra = '''
const string pageSql = """QUERY""";
foreach (int n in new[] {2,4})
{
    Observe(pageSql, Enumerable.Repeat("k", n).ToArray(), "B", n);
    Check(probe.Unknown.Count == 0 && probe.ReverseLimits.SequenceEqual([n]), "pair count and bound");
}
foreach (int n in new[] {0,3,6})
{
    Observe(pageSql, Enumerable.Repeat("k", n).ToArray(), "B", 2);
    Check(probe.Unknown.Count == 1, "invalid pair count");
}
foreach (var sql in new[] {pageSql.Replace("order by l.id", "order by s.id"),
    pageSql.Replace("limit $3", "limit 500"), pageSql.Replace("[3]", "[1]")})
{
    Observe(sql, new[] {"a","b"}, "A", 2);
    Check(probe.Unknown.Count == 1 && probe.ReverseLimits.Count == 0, "different pair or page");
}
'''.replace("QUERY", QUERY)
    digest = check_probe(args.matrix, observe, extra)
    replay_checked(args.base, args.matrix, "gpt-Conventional-matched-10-4", digest, observe, "values_check.json")
