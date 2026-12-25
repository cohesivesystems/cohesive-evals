"""Exercise the shared final I8 timeline before capturing each application's own C1 parent."""

from c1_checks import OP, balances, dates, first, i7, i8, request, require, serve


def verify_parent(host, runtime, tokens, keys):
    """Drive both inherited feeds, recording a real operator override between partner pages."""
    order = i7.oracle.path(keys[i8.POST])
    require("keys/distinct", len(set(keys.values())), 2)

    def report(first_pages, second_pages):
        """Read both reports at the same stable page boundaries as the I8 coverage oracle."""
        for partner, pages in [(i8.GET, first_pages), (i8.POST, second_pages)]:
            require(f"parent/{partner}/{pages}", request(host, tokens[OP], f"/partners/{partner}/coverage"),
                    (200, i8.oracle.expected(partner, pages, i8.NOW)))

    with i7.live(host) as live, i8.cartons(host) as cartons, serve(host, runtime=runtime):
        i8.idle(host, live, cartons)
        i8.access(host, tokens)
        report(1, 5)
        for gate in range(5):
            i7.checks.await_idle(host, cartons, "parent", gate + 1, gate=gate)
            report(1, 6 + gate)
            if gate == 0:
                require("parent/date", i7.oracle.reschedule(host, tokens[OP], order, "2027-02-02"), 204)
        first.await_event(host, live, "resume", ["live", 2, "idle"], 2, "live-1")
        report(2, 10)
        balances(host, tokens, keys, 5, 2)
        dates(host, tokens, order, "Side entrance")
        i7.formats.checks.check_source("parent/cartons", first.trace(cartons), "cartons", 0, 5)
        i7.formats.checks.check_source("parent/live", first.trace(live), "live", 1, 1)
