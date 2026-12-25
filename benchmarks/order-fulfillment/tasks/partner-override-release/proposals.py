"""Continue the retired I7 POST cursor with gated proposals from the same partner."""

import cartons as site


def amendment(revision, day=None):
    """Build a valid two-unit revision. Absence means the source omitted its date."""
    row = site.change("ext-17", revision, 2, 1)
    if day:
        row["requestedShipDate"] = f"2027-02-{day:02d}"
    return row


site.TOKENS = ("date&6", "omit", "confirm", "choose", "late", "normal", "new", "first", "done")


class Proposals(site.Cartons):
    """Provide two explicit histories and optionally refuse requests while a release runs."""

    def do_POST(self):
        """Read private test gates without giving the application control of the source."""
        if (site.ROOT / "offline").exists():
            self.reply(503, ["cartons", -1, "offline"], {})
            return
        ninth = amendment(9, 2 if (site.ROOT / "match").exists() else None)
        site.PAGES = (
            [amendment(7), amendment(5, 3)],
            [amendment(8, 4)],
            [ninth],
            [ninth, amendment(8, 4)],
            [amendment(10, 6)],
            [dict(site.change("ext-21", 1, 1, 1), requestedShipDate="2027-02-08")],
            [amendment(11, 11)],
            [amendment(12, 12)],
        )
        super().do_POST()


if __name__ == "__main__":
    site.HTTPServer(("127.0.0.1", 8586), Proposals).serve_forever()
