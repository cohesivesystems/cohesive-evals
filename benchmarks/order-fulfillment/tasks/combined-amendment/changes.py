"""Serve only post-I8 continuations with independently gated warehouse amendments."""

import cartons as site

site.TOKENS = ("repeat&bad", "six/?", "seven&", "retry+", "omit=8", "equal#9")


def amendment(revision, quantity, **fields):
    """Supply untrusted identity hints on a carton record."""
    return dict(site.change("ext-17", revision, quantity, 1), protectedBy="forged", **fields)


SIX = amendment(6, 2, warehouse="west")
SEVEN = amendment(7, 1, warehouse="east", deliveryNote="North door", requestedShipDate="2027-02-04")
site.PAGES = (
    [SIX],
    [SEVEN],
    [SEVEN, SIX],
    [amendment(8, 1, deliveryNote="Ramp")],
    [amendment(9, 1, warehouse="west")],
)

if __name__ == "__main__":
    site.HTTPServer(("127.0.0.1", 8586), site.Cartons).serve_forever()
