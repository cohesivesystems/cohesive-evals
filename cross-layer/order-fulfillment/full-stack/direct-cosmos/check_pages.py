"""Fuzz both actual eligibility implementations using independent public order and stock facts."""
import argparse
import json
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "warehouse-broker"))
from verify_broker import command, compiled_host, equal
from page_oracle import Order, page


def fixture(seed):
    """Generate a bounded snapshot with ties, held orders, incomplete allocations and split demand."""
    rng = random.Random(seed)
    ids = [f"order-{i}" for i in range(96)] + ["\ue000", "\U00010000"]
    orders, sites, lines = {}, {}, {}
    tickets, images = [], []
    stock = {("A","x"):rng.randint(1,4), ("A","y"):2, ("B","x"):1}
    for i,key in enumerate(ids):
        demand = [("x",1)] if i<60 or i>=96 else [(rng.choice(["x","x","y","z"]),rng.randint(1,2)) for _ in range(rng.randint(1,3))]
        remaining = sum(qty for _,qty in demand)
        varied = 60 <= i < 96
        order = Order(rng.choice(["Packed","Packed","Draft"]) if varied else "Packed",
                      remaining + (1 if varied and rng.random()<.2 else 0),
                      varied and rng.random()<.5, rng.randint(0,remaining))
        site = "B" if varied and rng.random()<.2 else "A"
        priority = 3 if i>=96 else rng.randint(0,3)
        orders[key], sites[key], lines[key] = order, (site,priority), demand
        tickets.append(dict(id=key,location=site,priority=priority,status=order.status,held=order.held,
                            remaining=order.remaining,released=order.released))
        for sku,qty in demand:
            images.append(dict(id=str(len(images)),orderId=key,sku=sku,quantity=qty))
    rng.shuffle(images)
    rng.shuffle(tickets)
    stocks = [dict(id=site+sku,location=site,sku=sku,units=units) for (site,sku),units in stock.items()]
    return dict(tickets=tickets,lines=images,stocks=stocks),page("A",orders,sites,lines,stock)


def verify(work):
    """Exercise the application's compiled method through a temporary offline runner on the locked feed."""
    with compiled_host(work) as (host, build):
        build.check_returncode()
        command(host, "mkdir", "Check")
        project = """<Project Sdk="Microsoft.NET.Sdk.Web"><PropertyGroup><OutputType>Exe</OutputType></PropertyGroup>
<ItemGroup><ProjectReference Include="../src/Fulfillment.Application/Fulfillment.Application.csproj"/></ItemGroup></Project>"""
        for filename, text in (("Check.csproj", project), ("Program.cs", (HERE/"CheckPages.cs").read_text())):
            command(host, "sh", "-ec", 'printf "%s" "$1" > "$2"', "sh", text, "Check/"+filename)
        built = command(host,"dotnet","build","Check","-m:1",check=False)
        if built.returncode:
            raise RuntimeError(built.stdout + built.stderr)
        for seed in range(64):
            data, _ = fixture(seed)
            command(host,"sh","-ec",'printf "%s\\n" "$1" >> /tmp/cases',"sh",json.dumps(data))
        output = command(host,"sh","-ec","dotnet Check/bin/Debug/net10.0/Check.dll < /tmp/cases")
        rows = output.stdout.splitlines()
        equal("fuzz-case-count",64,len(rows))
        for seed,row in enumerate(rows):
            equal("fuzz-page-"+str(seed),fixture(seed)[1],json.loads(row))
        return dict(seeds=64,ordersPerSeed=98,pageSize=50,kind="passed")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(verify(args.work.resolve()),indent=2)+"\n")
