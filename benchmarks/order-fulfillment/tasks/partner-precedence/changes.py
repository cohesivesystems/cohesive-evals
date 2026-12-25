"""Serve one gated POST page per partner revision from the I7.1 handoff."""

import cartons as site


def proposal(revision, day, note=None):
    """Keep quantity fixed while the date and optionally the note change."""
    row = site.change("ext-17", revision, 2, 1)
    row["requestedShipDate"] = f"2027-02-{day:02d}"
    if note:
        row["deliveryNote"] = note
    return row


site.TOKENS = ("date/5", "combined", "latest", "replayed", "race-one", "race-two")
SIX = proposal(6, 6, "Side dock")
SEVEN = proposal(7, 7)
site.PAGES = ([SIX], [SEVEN], [SEVEN, SIX], [proposal(8, 8)], [proposal(9, 9)])

if __name__ == "__main__":
    site.HTTPServer(("127.0.0.1", 8586), site.Cartons).serve_forever()
