"""Score whole-order subsets by exhaustive enumeration; the application may choose any optimum."""
from itertools import combinations


def optimum(rows,capacity=40):
    """Return every optimal subset within the time limit on the bounded qualification panel."""
    best=0
    winners={frozenset()}
    for size in range(1,len(rows)+1):
        for selected in combinations(rows,size):
            if sum(rows[k]["minutes"] for k in selected)>capacity:
                continue
            value=sum(rows[k]["value"] for k in selected)
            if value>best:
                winners=set()
                best=value
            if value==best:
                winners.add(frozenset(selected))
    return best,winners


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
