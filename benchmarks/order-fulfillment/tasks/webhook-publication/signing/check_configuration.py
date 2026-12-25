"""Probe reference startup rejection separately from the W3 behavioral grade."""

import argparse
from pathlib import Path

from qualify_signing import FILE, URLS, credential, provision, restored, t
from qualify_subscriptions import command, expect


def probe(arm, parent, work):
    """Bracket incomplete and malformed configurations with successful starts of the same binary."""
    customers = [dict(id=key, url=url, granted=["shipment"], requested=["shipment"])
                 for key, url in URLS.items()]
    valid = {key: credential("active") for key in URLS}
    with restored(arm, parent, work, customers, configure=lambda host: provision(host, FILE, valid),
                  WEBHOOK_SIGNING_FILE=FILE) as (host, runtime, _, build):
        if build.returncode:
            raise RuntimeError("Configuration probe could not build " + arm)
        with t.serve(host, runtime=runtime):
            expect("startup/control", t.http(host)[0], 200)
        rejected = []
        for name, config in [
            ("missing-b", dict(a=valid["a"])),
            ("short-b", dict(valid, b=dict(keyId="active", secret="YQ=="))),
        ]:
            provision(host, FILE, config)
            # A timeout, failed launcher or absent executable is never evidence of rejection.
            result = command(host, "timeout", "8", *runtime.program, *runtime.listen, check=False, timeout=12)
            if result.returncode in (124, 125, 126, 127):
                raise RuntimeError("Invalid startup control did not exit reliably: " + name)
            expect("startup/" + name, result.returncode != 0, True)
            for item in valid.values():
                expect("startup/credential-disclosure", item["secret"] in result.stdout + result.stderr, False)
            rejected.append(name)
        provision(host, FILE, valid)
        with t.serve(host, runtime=runtime):
            expect("startup/repaired", t.http(host)[0], 200)
        return dict(source=t.digest(work), rejected=rejected, repaired=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parents", type=Path)
    parser.add_argument("references", type=Path)
    args = parser.parse_args()
    for name in ("cohesive", "conventional", "alchemy"):
        result = probe(name, args.parents.resolve() / name, args.references.resolve() / name)
        t.record(args.references / (name + "-startup.json"), result)
        print(name, result)
