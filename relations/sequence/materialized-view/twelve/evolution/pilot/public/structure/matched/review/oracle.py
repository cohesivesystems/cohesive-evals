"""Derive behavior and change impacts from the independent domain fixture, without loading app code."""
from string import ascii_lowercase


def expected(stage):
    """Evaluate the two eligibility rules over one independent snapshot per probe."""
    if stage not in (11, 12):
        raise ValueError(stage)
    loads = dict(A="c", B="c", C="d", D="d", E="m", F="c", G="c", H="m")
    stops = dict(A="XX", B="Y", C="X", D="Y", E="X", F="Z", G="X", H="Y")
    if stage == 12:
        stops.update(G="", H="")
    aliases = {"cX": "", "mX": "North", "mY": "South", "cZ": "Annex"}
    names = {"X": "West", "Y": "East"}

    def visits(root, revised=False, *, tables=aliases, sites=names, customers="cd"):
        """Return one name per visible stop, testing existence before applying fallback."""
        customer = loads[root]
        return [tables.get(customer + site, sites[site])
                if site in sites and (revised or customer in customers) else sites.get(site)
                for site in stops[root]]

    def alias_owners(*pairs, revised=False):
        """Union eligible old and new consumers and deduplicate multiple visits."""
        return sorted(root for root, owner in loads.items()
                      if (revised or owner in "cd") and any(
                          site in names and owner + site in pairs for site in stops[root]))

    x_owners = sorted(root for root, sites in stops.items() if "X" in sites)
    arrival = visits("E", customers="cdm")
    values = [visits("A"), visits("E"), visits("F"), visits("G"), visits("A", tables={}),
              arrival, visits("F", sites={**names, "Z": "Depot"}), alias_owners("cX", "dY"),
              x_owners, alias_owners("mX"), ["C"], ["B", "G"] if stage == 11 else [], ["A"]]

    def observations(revised):
        """Evaluate precisely the named output or refresh set, independent of implementation sites."""
        return [visits("E", revised), visits("F", revised), alias_owners("mX", revised=revised),
                visits("A", revised), x_owners, visits("H", revised),
                alias_owners("mY", "dY", revised=revised), arrival, alias_owners("cZ", revised=revised),
                alias_owners("cX", "mX", revised=revised)]

    impacts = [f"P{i}" for i, (old, new) in enumerate(zip(observations(False), observations(True),
                                                         strict=True), 1) if old != new]
    return dict(zip(ascii_lowercase[:13], values, strict=True), impact=impacts)
