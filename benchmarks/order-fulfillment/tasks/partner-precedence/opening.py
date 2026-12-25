"""Supply two dates without a note to the I7.1 application before cutover."""

import cartons as site

site.TOKENS = ("end!4", "date+4", "date/5")
site.PAGES = (
    [dict(site.change("ext-17", 4, 3, 1), requestedShipDate="2027-02-01")],
    [dict(site.change("ext-17", 5, 2, 1), requestedShipDate="2027-02-03")],
)

if __name__ == "__main__":
    site.HTTPServer(("127.0.0.1", 8586), site.Cartons).serve_forever()
