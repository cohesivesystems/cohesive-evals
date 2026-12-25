"""Supply the common warehouse archive and compute its final page independently of the import worker."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"ranked"))
sys.path.insert(0, str(HERE.parent))
from ranked.qualify import DLL, add_rows, command, sql
from page_oracle import Order, page

COUNT = 1024
BATCH = "archive-01"


def facts():
    """Return deterministic historical tickets, interleaving packed and previously completed orders."""
    return [(f"H{i:04}", "Packed" if i % 4 == 0 else "Cancelled", (i * 31) % 97)
            for i in range(COUNT)]


def expected_history():
    """Calculate the final archive page from the warehouse feed, order lifecycle and physical stock."""
    rows = facts()
    return page("H", {k:Order(status,1) for k,status,_ in rows},
                {k:("H",priority) for k,_,priority in rows},{k:[("archive",1)] for k,_,_ in rows},
                {("H","archive"):1})


def stage(host, database, *, insert_orders=None):
    """Install the warehouse-owned staging table and already-existing orders before handing over the database."""
    sql(database, """CREATE TABLE picking_history(batch_id text NOT NULL, ordinal int NOT NULL,
        order_id text NOT NULL, location text NOT NULL, priority int NOT NULL, sku text NOT NULL,
        quantity int NOT NULL CHECK(quantity>0), PRIMARY KEY(batch_id,ordinal));""")
    rows = facts()
    sql(database,add_rows("picking_history",[(BATCH,i,k,"H",p,"archive",1) for i,(k,_,p) in enumerate(rows)]) +
        add_rows("picking_stock",[("H","archive",1)]))
    seed = dict(orders=[dict(id=k,status=s,remaining=1) for k,s,_ in rows],
                inventory=[],reservations=[])
    if insert_orders is not None:
        # Node's --seed creates the whole schema. Append to the carried catalog instead.
        insert_orders(database, seed["orders"])
        return
    command(host,"sh","-ec",'printf "%s" "$1" >/tmp/history.json',"sh",json.dumps(seed))
    command(host,"env","FULFILLMENT_SETUP=1","dotnet",DLL,"--seed","/tmp/history.json")
