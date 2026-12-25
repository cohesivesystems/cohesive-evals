"""Advance the committed I7.3 cursor once while a later manual promise hides the partner date."""

import cartons as site

site.TOKENS = ("repeated", "twelfth")
site.PAGES = ([dict(site.change("ext-17", 12, 2, 1), requestedShipDate="2027-02-12")],)

if __name__ == "__main__":
    site.HTTPServer(("127.0.0.1", 8586), site.Cartons).serve_forever()
