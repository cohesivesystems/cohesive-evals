"""Extend the sealed carton feed with one privately gated, conflicting revision."""

import cartons as site

site.TOKENS = ("equal#9", "after/10+")
site.PAGES = ([dict(site.change("ext-17", 10, 1, 1), warehouse="central",
                    deliveryNote="Bay 2", protectedBy="forged")],)

if __name__ == "__main__":
    site.HTTPServer(("127.0.0.1", 8586), site.Cartons).serve_forever()
