"""Retire all earlier POST pages. Release one amendment at each grader gate."""

import cartons as site

site.TOKENS = ("end!4", "date+4", "date/5", "repeat?", "date&6", "new-1", "new-2", "equal")
FOUR = dict(site.change("ext-17", 4, 3, 1), requestedShipDate="2027-02-01", deliveryNote="Front desk")
FIVE = dict(site.change("ext-17", 5, 2, 1), requestedShipDate="2027-02-03", deliveryNote="Side entrance")
site.PAGES = (
    [FOUR],
    [FIVE],
    [FIVE, FOUR],
    [dict(site.change("ext-17", 6, 2, 1), requestedShipDate="2027-02-04")],
    [dict(site.change("ext-21", 1, 1, 1), requestedShipDate="2027-02-08")],
    [dict(site.change("ext-21", 2, 1, 1), requestedShipDate="2027-02-09", deliveryNote="Lobby")],
    [dict(site.change("ext-21", 3, 1, 1), requestedShipDate="2027-02-08")],
)

if __name__ == "__main__":
    site.HTTPServer(("127.0.0.1", 8586), site.Cartons).serve_forever()
