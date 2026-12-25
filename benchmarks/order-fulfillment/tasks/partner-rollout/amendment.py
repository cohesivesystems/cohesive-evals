"""Release partner revision 13 once, only after a policy change has begun."""

import cartons as site

site.TOKENS = ("twelfth", "thirteenth")
site.PAGES = ([dict(site.change("ext-17", 13, 2, 1), requestedShipDate="2027-02-13")],)

if __name__ == "__main__":
    site.HTTPServer(("127.0.0.1", 8586), site.Cartons).serve_forever()
