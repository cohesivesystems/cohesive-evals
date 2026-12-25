"""Adapt the standalone fulfillment grader to the shared JSON oracle."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from cohesive_evals.oracles.queries import report


ZONES={"A":"America/Los_Angeles","B":"Asia/Tokyo","H":"UTC"}
ORDERS=[
    ("ticket-a","A",4,"2026-10-31T12:00:00Z","2026-11-01T08:30:00Z"),
    ("ticket-b","A",3,"2026-10-31T12:00:00Z","2026-11-01T09:30:00Z"),
    ("ticket-c","A",5,"2026-11-01T08:10:00Z","2026-11-02T08:00:00Z"),
    ("prior","A",2,"2026-10-30T13:00:00Z","2026-10-31T22:00:00Z"),
    ("tokyo","B",3,"2026-10-31T13:00:00Z","2026-11-01T15:00:00Z"),
]
INITIAL=[
    ("hold-a","ticket-a","hold",4,"2026-10-31T22:00:00Z"),
    ("part-a","ticket-a","ship",2,"2026-11-01T08:00:00Z"),
    ("hold-c","ticket-c","hold",5,"2026-11-01T08:15:00Z"),
    ("release-c","ticket-c","release",2,"2026-11-02T07:59:59Z"),
    ("at-midnight","ticket-c","ship",4,"2026-11-02T08:00:00Z"),
    ("ship-b","ticket-b","ship",3,"2026-11-01T09:30:01Z"),
    ("prior-hold","prior","hold",2,"2026-10-30T15:00:00Z"),
    ("tokyo-hold","tokyo","hold",2,"2026-11-01T14:59:59Z"),
]
LATE=("late-a","ticket-a","ship",2,"2026-11-01T08:30:00Z")
