"""Continue the I7.2 cursor with an explicit equal note, then a date-only update and stale replay."""

import cartons as site

TEN = dict(site.change("ext-17", 10, 2, 1), requestedShipDate="2027-02-10", deliveryNote="Side dock")
ELEVEN = dict(site.change("ext-17", 11, 2, 1), requestedShipDate="2027-02-11")
site.TOKENS = ("race-two", "tenth", "eleventh", "repeated")
site.PAGES = ([TEN], [ELEVEN], [TEN, ELEVEN])

if __name__ == "__main__":
    site.HTTPServer(("127.0.0.1", 8586), site.Cartons).serve_forever()
