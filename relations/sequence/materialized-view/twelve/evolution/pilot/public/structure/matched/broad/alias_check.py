"""Replay a bounded owner page whose ORDER BY uses the projected key alias."""
import argparse
from functools import partial
from pathlib import Path

from pair_replay import check_probe, replay_checked

QUERY = ("select distinct s.load_id as root from stops s join loads l on l.id=s.load_id "
         "join customers c on c.id=l.customer_id "
         "join unnest($1::text[], $4::text[]) p(c,f) on (c.id,s.facility_id)=(p.c,p.f) "
         "where s.load_id>$2 and not s.cancelled order by root limit $3")


WRAPPED = "select root from (" + QUERY.split("where ")[0] + (
    "where not s.cancelled and s.load_id>$2) owners order by root limit $3")


def observe(work, query=QUERY):
    """Resolve only the tested alias before the original array and keyset checks."""
    path = work / "Probe.cs"
    source = path.read_text()
    marker = "            ObserveArrayLookup(text, values);"
    if source.count(marker) != 1:
        raise ValueError("Changed observer")
    code = '''
            if (text == """QUERY""")
                text = """CANONICAL""";
'''.replace("QUERY", query).replace("CANONICAL", QUERY.replace("order by root", "order by s.load_id"))
    path.write_text(source.replace(marker, code + marker))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("matrix", type=Path)
    args = parser.parse_args()
    extra = '''
const string pageSql = """QUERY""";
string[] oneKey = ["x"];
Observe(pageSql, oneKey, "A", 2, oneKey);
Check(probe.Unknown.Count == 0 && probe.ReverseLimits.SequenceEqual([2]), "ordered alias");
Observe(pageSql, new[] {"x","y"}, "B", 2, new[] {"a","b"});
Check(probe.Unknown.Count == 0 && probe.ReverseLimits.SequenceEqual([2]), "two pairs");
Observe(pageSql.Replace("s.load_id as root", "s.id as root"), oneKey, "A", 2, oneKey);
Check(probe.Unknown.Count == 1, "wrong projection");
Observe(pageSql, oneKey, "A", 3, oneKey);
Check(probe.ReverseLimits.SequenceEqual([3]), "preserve actual page size");
Observe(pageSql, oneKey, "A", 2, new[] {"x", "y"});
Check(probe.Unknown.Count == 1, "unpaired keys");
foreach (var sql in new[] {pageSql.Replace("order by root", "order by s.id"),
    pageSql.Replace("limit $3", "limit 500"), pageSql.Replace("s.load_id>$2", "s.id>$2")})
{
    Observe(sql, oneKey, "A", 2, oneKey);
    Check(probe.Unknown.Count == 1 && probe.ReverseLimits.Count == 0, "invalid keyset");
}
'''
    for trial, query in ((2, QUERY), (4, WRAPPED)):
        patch = partial(observe, query=query)
        digest = check_probe(args.matrix, patch, extra.replace("QUERY", query))
        replay_checked(args.base, args.matrix, f"gpt-Conventional-matched-12-{trial}", digest, patch,
                       f"alias_{trial}.json")
