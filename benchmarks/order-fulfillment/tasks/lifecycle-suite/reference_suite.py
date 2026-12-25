"""Construct a fixed contract-based reference suite, independent of session outputs and mutant selection."""
from dataclasses import asdict
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"driver"))
from release_oracle import Order,step

SCENARIOS = {
    "held dispatch": ["ship:1","release-quantity:1","ship:1","ship:1"],
    "sequential grants": ["release-quantity:1","release-quantity:2","ship:3","hold"],
    "repeated partial grant": ["release-quantity:2","release-quantity:2","ship:2","ship:1"],
    "renewed hold": ["release-quantity:2","hold","ship:1","release-quantity:3"],
    "unheld dispatch": ["release","release-quantity:1","ship:2","ship:1"],
    "invalid quantities": ["release-quantity:0","release-quantity:-1","release-quantity:2147483647","ship:0"],
    "unpack and resume": ["unpack","release-quantity:1","pack","release-quantity:1"],
    "permitted repeats": ["pack","unpack","unpack","pack"],
    "completed shipment": ["release-quantity:3","ship:3","release","ship:1"],
    "draw down in parts": ["release-quantity:3","ship:1","ship:1","ship:1"],
    "order capacity": ["release","ship:4","ship:-1","ship:3"],
    "full release clears allowance": ["release-quantity:1","release","hold","ship:1"],
}


def build(scenarios=SCENARIOS):
    """Use the independent product specification to label every step of the published control paths."""
    suite=[]
    for name,path in scenarios.items():
        state=Order()
        rows=[]
        for token in path:
            op,_,value=token.partition(":")
            status,state=step(state,op,int(value) if value else None)
            rows.append(dict(command=token,accepted=status==200,**asdict(state)))
        suite.append(dict(name=name,steps=rows))
    return suite


if __name__=="__main__":
    print(json.dumps(build(),indent=2))
