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
