"""Extend the I5 HTTP fixture with a mixed page, bad-only page and same-version repair."""

import cartons as site

# The old host sees the first valid amendment before its database is handed to I6.
site.TOKENS = (None, "ct+/&=漢", "mixed/+", "bad?=", "fixed&", "end!4")
BAD = site.change("ext-17", 3, 0, 2)
FIX = site.change("ext-17", 3, 3, 1)
site.PAGES = (
    [site.change("ext-17", 2, 1, 1)],
    [site.change("ext-18", 1, 1, 1), BAD, site.change("ext-19", 1, 65536, 65536),
     site.change("ext-20", 1, 1, 1)],
    [site.change("ext-18", 2, -1, -1), BAD],
    [FIX],
    [FIX, BAD],
)

if __name__ == "__main__":
    site.HTTPServer(("127.0.0.1", 8586), site.Cartons).serve_forever()
