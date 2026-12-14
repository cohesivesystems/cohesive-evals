"""Calculate local allocations and complete ordered pages using only retained business facts and writer changes."""
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"search-cutover"))
from cutover_pages import facts


class Warehouse:
    """Bounded two-warehouse picking workload, including the carried order-ownership transfer."""

    def __init__(self):
        """Reconstruct the confirmed lines, default locations, priorities and physical stock."""
        self.orders,self.assignments,lines,self.stock=facts(moved=True)
        self.lines={f"{order}-{i}":(order,sku,qty,None) for order,items in lines.items() for i,(sku,qty) in enumerate(items)}
        self.lines["P020-0"]=("P001","x",1,None)
        for i in range(66,106):
            self.assignments[f"P{i:03}"]=("B",0)

    def allocate(self,line,warehouse):
        """Change exactly one line's location; None restores the current default."""
        order,sku,quantity,_=self.lines[line]
        self.lines[line]=(order,sku,quantity,warehouse)

    def demand(self,order):
        """Aggregate actual ticket units by effective warehouse and SKU before any eligibility checks."""
        return Counter({}) if order not in self.assignments else self._demand(order)

    def _demand(self,order):
        """Retain repeated lines for the same SKU and site."""
        result=Counter()
        for key,sku,qty,override in self.lines.values():
            if key==order:
                result[(override or self.assignments[key][0],sku)] += qty
        return result

    def allocations(self,order):
        """Project all local units, independently of stock and page eligibility."""
        totals=Counter()
        for (site,_),qty in self.demand(order).items():
            totals[site]+=qty
        return [dict(warehouse=site,units=totals[site]) for site in sorted(totals,key=lambda s:s.encode("utf-16-be"))]

    def page(self,site):
        """Keep globally complete orders with locally covered quantities and apply the public page limit."""
        result=[]
        for order,state in self.orders.items():
            if state.status!="Packed" or state.remaining<=0 or state.held and state.released<state.remaining:
                continue
            demand=self.demand(order)
            local={sku:q for (warehouse,sku),q in demand.items() if warehouse==site}
            if sum(demand.values())!=state.remaining or not local:
                continue
            if all(self.stock.get((site,sku),0)>=qty for sku,qty in local.items()):
                result.append(dict(orderId=order,priority=self.assignments[order][1]))
        return sorted(result,key=lambda r:(-r["priority"],r["orderId"].encode("utf-16-be")))[:50]
