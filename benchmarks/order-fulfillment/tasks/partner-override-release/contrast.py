"""Serve the I7 pages through revision six, varying only the presence of the last date."""

import json

from amendments import site


class Contrast(site.Cartons):
    """Read the fixture switch before serving each gated page."""

    def reply(self, status, event, page):
        """Save the actual last amendment for independent fixture verification."""
        if event == ["cartons", 3, "page"]:
            (site.ROOT / "last.json").write_text(json.dumps(page["changes"]))
        super().reply(status, event, page)

    def do_POST(self):
        """Send the protected date explicitly or leave the field absent from revision six."""
        last = site.change("ext-17", 6, 2, 1)
        if (site.ROOT / "match").exists():
            last["requestedShipDate"] = "2027-02-02"
        site.PAGES = (*site.PAGES[:3], [last])
        super().do_POST()


if __name__ == "__main__":
    site.HTTPServer(("127.0.0.1", 8586), Contrast).serve_forever()
