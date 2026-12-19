"""Compare both reports with the same hand-recorded warehouse dispatch ledger."""

from activity_checks import request
from checks import require
from grade_release import serve
from recovery_checks import edit


ROUTE = "/reports/shipped-units"
FIRST = [{"day": "2027-03-31", "units": 1}]
LIVE = FIRST + [{"day": "2027-04-01", "units": 2}]
FINAL = FIRST + [{"day": "2027-04-01", "units": 3}]


def dispatch_before_upgrade(host, actor):
    """Commit a shipment on the original host. The legacy opening already includes an older unit."""
    with serve(host):
        require("prior/ship", edit(host, actor, "sample", "ship", 1)[0], 200)
        require("prior/release", edit(host, actor, "legacy", "release-quantity", 1)[0], 200)
        require("prior/route", request(host, actor, ROUTE)[0], 404)


def check_report(host, reader, label, expected):
    """Require an exact array including order, date strings, integer counts and field visibility."""
    require(label, request(host, reader, ROUTE), (200, expected))


def exercise_daily(host, tokens, fixture, *, cross_midnight=False):
    """Verify independent facts before and after a witnessed commit during an empty rebuild."""
    operator, reader, integration = tokens
    stages = []
    final = LIVE + [{"day": "2027-04-02", "units": 1}] if cross_midnight else FINAL

    def observe(label, expected):
        """Record only a completed exact HTTP comparison."""
        check_report(host, reader, label, expected)
        stages.append(label)

    with serve(host):
        require("anonymous", request(host, None, ROUTE)[0], 401)
        require("integration", request(host, integration, ROUTE)[0], 403)
        observe("earlier", FIRST)
        require("held", edit(host, operator, "sample", "ship", 2)[0], 409)
        with fixture.abort_shipment():
            status = edit(host, operator, "legacy", "ship", 2)[0]
        require("abort/status", 500 <= status < 600, True)
        observe("rejected-and-aborted", FIRST)
        require("live/ship", edit(host, operator, "legacy", "ship", 2)[0], 200)
        observe("incremental", LIVE)
        fixture.clean_rebuild()
        observe("clean", LIVE)
        with fixture.overlap():
            if cross_midnight:
                fixture.set_time("2027-04-02 00:00:00+00")
            require("overlap/ship", edit(host, operator, "sample", "ship", 1)[0], 200)
        observe("concurrent", final)
        for attempt in ("cancel", "retry"):
            require(attempt, edit(host, operator, "sample"),
                    (200, dict(id="sample", status="Cancelled", outstanding=0, shipped=2, cancelled=1)))
            observe(attempt + "/report", final)
        fixture.replay()
        observe("redelivery", final)
        fixture.clean_rebuild()
        observe("rebuilt", final)

    with serve(host):
        observe("restart", final)
        require("opening/unchanged", request(host, reader, "/orders/legacy/revisions/0"),
                (200, dict(id="legacy", revision=0, status="Packed", held=True, remaining=2,
                           released=1, shipped=1, cancelled=0)))
        require("legacy/balance", request(host, reader, "/orders/legacy/reservation-balance"),
                (200, dict(id="legacy", status="Shipped", outstanding=0, shipped=3, cancelled=0)))
    return dict(stages=stages, totals=final, faultStatus=status)
