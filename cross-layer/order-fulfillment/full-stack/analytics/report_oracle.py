"""Calculate historical warehouse results from receipt identities and business instants using the IANA time zone."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


def report(site, day, zones, orders, deliveries):
    """Deduplicate delivery facts, reconstruct each deadline and local midnight, and aggregate integer results."""
    if site not in zones:
        return None
    zone=ZoneInfo(zones[site])
    local_day=date.fromisoformat(day)
    end=datetime.combine(local_day+timedelta(days=1),time.min,zone)
    events={}
    for identity,order,kind,units,at in deliveries:
        fact=(order,kind,units,datetime.fromisoformat(at))
        if identity in events and events[identity]!=fact:
            raise ValueError("Contradictory copies of a source event")
        events[identity]=fact
    due=ontime=held=0
    for order,warehouse,quantity,created,promised in orders:
        deadline=datetime.fromisoformat(promised)
        if site!=warehouse or datetime.fromisoformat(created)>=end:
            continue
        totals={"ship":0,"hold":0,"release":0}
        timely=0
        for key,kind,units,at in events.values():
            if key!=order:
                continue
            if kind=="ship" and at<=deadline:
                timely+=units
            if at<end:
                totals[kind]+=units
        if deadline.astimezone(zone).date()==local_day:
            due+=1
            ontime+=int(timely>=quantity)
        held+=min(max(0,quantity-totals["ship"]),max(0,totals["hold"]-totals["release"]))
    return dict(warehouse=site,date=day,dueOrders=due,onTimeOrders=ontime,
                onTimeBasisPoints=10000*ontime//due if due else None,heldUnits=held)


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
