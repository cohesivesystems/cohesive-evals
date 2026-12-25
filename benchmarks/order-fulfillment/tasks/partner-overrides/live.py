"""Hold the GET partner at a real I6 continuation, then send a conflicting identity hint."""

import backlog as site

site.PAGES["live"] = [
    [site.order(17, 1, 2)],
    [dict(site.order(17, 2, 2), requestedShipDate="2027-02-07", protectedBy="forged")],
]

if __name__ == "__main__":
    site.ThreadingHTTPServer(("127.0.0.1", 8585), site.Backlog).serve_forever()
