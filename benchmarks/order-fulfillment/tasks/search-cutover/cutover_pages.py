"""Independent complete-page expectations at the carried checkpoint and after two warehouse mutations."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"historical"))
from fixture import expected_history
from page_oracle import Order, page


def facts(*, short=False, moved=False):
    """Reconstruct the final ranked fixture, including the missing-SKU exclusion and ordinal ties."""
    ids=[f"P{i:03}" for i in range(118)]+["\ue000","\U00010000"]
    orders={k:Order("Packed",2) for k in ids}
    orders["P016"]=Order("Packed",2,True,2)
    assignments={k:("B" if i<16 else "A",10 if 16<=i<65 else 0 if i<118 else 5) for i,k in enumerate(ids)}
    assignments["P018"]=("B",100)
    if moved:
        assignments["P016"]=("B",200)
    lines={k:[("x",1),("x",1)] for k in ids}
    lines["P017"]=[("x",1),("missing",1)]
    return orders,assignments,lines,{("A","x"):2,("B","x"):1 if short else 2}


def expected(site, *, short=False, moved=False):
    """Compute a whole committed location page from the carried, independently specified business facts."""
    if site=="H":
        return expected_history()
    return page(site,*facts(short=short,moved=moved))
