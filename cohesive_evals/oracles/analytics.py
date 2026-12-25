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
