"""Continue I7 carton updates, repair two older gaps in reverse order, then resend a bad copy."""

from amendments import site

site.TOKENS = (*site.TOKENS[:3], "fix/original", "fix earlier", "repeat&bad")
site.PAGES = (
    *site.PAGES[:2],
    [site.change("ext-18", 2, 1, 1)],
    [site.change("ext-19", 1, 1, 1)],
    [site.change("ext-19", 1, 65536, 65536)],
)

if __name__ == "__main__":
    site.HTTPServer(("127.0.0.1", 8586), site.Cartons).serve_forever()
