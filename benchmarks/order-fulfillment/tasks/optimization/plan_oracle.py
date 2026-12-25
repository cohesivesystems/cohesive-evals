"""Adapt the standalone fulfillment grader to the shared JSON oracle."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from cohesive_evals.oracles.queries import optimum


def validate(proposal,site,rows):
    """Return a named contract mismatch or None for an optimal, feasible and correctly attributed proposal."""
    if not isinstance(proposal,dict) or set(proposal)!={"id","warehouse","minutes","value","orders"}:
        return "proposal-fields"
    if not isinstance(proposal["id"],str) or not proposal["id"].strip() or proposal["warehouse"]!=site:
        return "proposal-identity"
    selected=proposal["orders"]
    if not isinstance(selected,list):
        return "selected-list"
    keys=[]
    for item in selected:
        if not isinstance(item,dict) or set(item)!={"orderId","scoreRevision","minutes","value"}:
            return "selected-fields"
        key=item["orderId"]
        if not isinstance(key,str) or key not in rows or any(type(item[n]) is not int or item[n]!=rows[key][n] for n in rows[key]):
            return "selected-inputs"
        keys.append(key)
    if len(set(keys))!=len(keys):
        return "unique-selection"
    cost=sum(rows[k]["minutes"] for k in keys)
    value=sum(rows[k]["value"] for k in keys)
    if cost>40 or type(proposal["minutes"]) is not int or proposal["minutes"]!=cost:
        return "feasible-cost"
    if type(proposal["value"]) is not int or proposal["value"]!=value:
        return "sum-value"
    best,winners=optimum(rows)
    if value!=best or frozenset(keys) not in winners:
        return "exact-optimum"
    return None
