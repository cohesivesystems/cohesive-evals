"""Replay the exact two-column alias existence query against the bounded-image observer."""
import argparse
from pathlib import Path

from pair_replay import replay

# Customer ID is unique. EXISTS filters each image without multiplying it by matching stops.
QUERY = ('select p."CustomerId",p."FacilityId" from jsonb_to_recordset($1::jsonb) as p("CustomerId" text, '
         '"FacilityId" text) join customers c on c.id=p."CustomerId" where exists ( select 1 from loads l '
         'join stops s on s.load_id=l.id and s.facility_id=p."FacilityId" '
         'where l.customer_id=c.id and not s.cancelled )')

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("matrix", type=Path)
    args = parser.parse_args()
    replay(args.base.resolve(), args.matrix.resolve(), "gpt-Conventional-gpt_publication-12-2",
           QUERY, 'p."CustomerId",')
