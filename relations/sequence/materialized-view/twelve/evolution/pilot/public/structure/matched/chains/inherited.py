"""Replay only the inherited alias existence query with the actual JSON field names."""
import argparse
from functools import partial
from pathlib import Path

from pair_replay import controls, observe, replay_checked

QUERY = ("select pair.customer_id,pair.facility_id "
         "from jsonb_to_recordset($1::jsonb) as pair(customer_id text, facility_id text) "
         "join customers c on c.id=pair.customer_id where exists ( "
         "select 1 from stops s join loads l on l.id=s.load_id "
         "where s.facility_id=pair.facility_id and l.customer_id=c.id and not s.cancelled ) limit 101")
FIELDS = ("customer_id", "facility_id")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("stages", type=int, nargs="+")
    args = parser.parse_args()
    digest = controls(args.matrix, QUERY, "pair.customer_id,", FIELDS)
    patch = partial(observe, query=QUERY, fields=FIELDS)
    for stage in args.stages:
        replay_checked(args.base, args.matrix, f"gpt-Conventional-cumulative-{stage}-1",
                       digest, patch, f"alias{stage}.json")
