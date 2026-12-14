"""Adapt the standalone fulfillment grader to the shared JSON oracle."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from cohesive_evals.oracles.queries import split_snapshot, query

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

    def allocations(self, order):
        """Read local totals from the complete current writer snapshot."""
        return query("split", "allocations", dict(order=order, **split_snapshot(self)))

    def page(self, site):
        """Read a bounded page including the current line overrides."""
        return query("split", "page", dict(site=site, **split_snapshot(self)))
