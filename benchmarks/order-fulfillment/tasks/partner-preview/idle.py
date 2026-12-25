"""Observe each provider request after the carried partner feed has settled at revision 13."""

import cartons as site

site.TOKENS = ("thirteenth",)
site.PAGES = ()

if __name__ == "__main__":
    site.HTTPServer(("127.0.0.1", 8586), site.Cartons).serve_forever()
