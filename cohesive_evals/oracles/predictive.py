"""Project the public forecast contract from a writer snapshot and provider observation."""
from datetime import datetime


def features(order,row):
    """Produce independent expected point-in-time features, including negative and fractional minute boundaries."""
    rev,seen,cut,units,held,released,priority=row
    minutes=(datetime.fromisoformat(cut)-datetime.fromisoformat(seen)).total_seconds()//60
    return dict(orderId=order,revision=rev,modelVersion="carrier-v3",remainingUnits=units,
                blockedUnits=max(0,units-released) if held else 0,priority=priority,minutesToCutoff=max(0,int(minutes)))


def view(current,scored,risk,asof,observed):
    """Construct public provenance independently of the app using the scored snapshot's age."""
    age=None if scored is None else max(0,int((datetime.fromisoformat(asof)-datetime.fromisoformat(observed)).total_seconds()))
    return dict(currentRevision=current,scoreRevision=scored,modelVersion="carrier-v3" if scored else None,
                riskBasisPoints=risk,ageSeconds=age)
