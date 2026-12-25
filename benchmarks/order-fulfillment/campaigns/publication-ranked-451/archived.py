"""Replay the twelve #441 CLI requests against packaged hosts, retaining counts only."""
import asyncio
from collections import Counter
import json
from pathlib import Path
import re
import sys

from controls import check, prior, read_json, record, validate
from cohesive_evals.evidence import trace_events

ROUTES = {"PUT /v2/picking-lines/{id}", "PUT /v2/picking-stock/{id}/{sku}"}
NEGATIVE = ("PUT /v2/nonexistent", "astronomy nebula", "UnregisteredGalaxy")
EXACT = ("PUT /v2/picking-lines/{id}", "Eligible", "warehouse/picks")


def archived(archive):
    """Pair literal query arguments with their observed pages without executing shell text."""
    for log in sorted((archive / "indexed/frozen").glob("*/events.jsonl.gz")):
        for event in trace_events(log):
            item = event["params"].get("item", {})
            command = item.get("command", "")
            if "cohesive navigate" not in command:
                continue
            terms = re.findall(r"cohesive navigate --query (?:'([^']+)'|(\w+))", command)
            output = item["aggregatedOutput"]
            pages = []
            for match in re.finditer(r'\{"snapshot":', output):
                page, _ = json.JSONDecoder().raw_decode(output[match.start():])
                if page.get("scope", "").startswith("Host source snapshot"):
                    pages.append(page)
            for (phrase, symbol), page in zip(terms, pages, strict=True):
                yield phrase or symbol, page


def validate_page(page, app):
    """Verify excerpt provenance and enforce a short response for broad queries."""
    for row in page["items"]:
        name, line = row["at"].rsplit(":", 1)
        source = (app / name).read_text().splitlines()[int(line) - 1].strip()
        if row["excerpt"] != (source if len(source) <= 160 else source[:159] + "…"):
            raise ValueError("Incorrect source excerpt")


def replay(root, archive):
    """Gate fresh sessions on route, publication, fallback and negative controls."""
    samples = list(archived(archive))
    if len(samples) != 12 or sum(not page["items"] for _, page in samples) != 7:
        raise ValueError("Wrong archive")
    folder = root / "indexed"
    work = folder / "trees" / prior.CS / "work"
    queries = tuple(query for query, _ in samples) + NEGATIVE + EXACT
    asyncio.run(check(folder, work=work, examples=["ElasticPublicationFixture", "CaptureContext"],
                      database=True, compact=True, navigation=True, navigation_queries=queries))
    pages = read_json(folder / "parity.json")["navigation"]
    validate(pages)
    for page in pages.values():
        validate_page(page, work / "src/Fulfillment.Application")
    if any(pages[q]["items"] for q in NEGATIVE) or any(pages[q]["items"][0]["symbol"] != q for q in EXACT):
        raise ValueError("Literal or negative control failed")
    totals = Counter(requests=len(samples), negatives=len(NEGATIVE), exact=len(EXACT))
    for query, old in samples:
        new = pages[query]
        items = new["items"]
        if new["snapshot"] != old["snapshot"] or not items:
            raise ValueError("Source drift or empty lookup")
        symbols = [row["symbol"] for row in items]
        if not {row["symbol"] for row in old["items"]}.issubset(symbols):
            raise ValueError("Lost literal match")
        if " " in query:
            if set(symbols[:2]) != ROUTES or "warehouse/picks" not in symbols or len(items) > 6:
                raise ValueError("Poor keyword ranking")
            totals["keyword"] += 1
        if query == "MapQuantities" and symbols != ["MapQuantities"]:
            raise ValueError("Missing method")
        if query == "PostgresPerInputIndex" and symbols != ["Index"]:
            raise ValueError("Missing property")
        totals["recovered"] += int(not old["items"])
        totals["beforeBytes"] += len(json.dumps(old, separators=(",", ":")).encode())
        totals["afterBytes"] += len(json.dumps(new, separators=(",", ":")).encode())
    if totals["keyword"] != 5:
        raise ValueError("Unexpected keyword cohort")
    record(root / "archive-check.json", dict(totals, revision=(root / "revision").read_text().strip()))
    print(dict(totals))


if __name__ == "__main__":
    replay(*map(Path, sys.argv[1:]))
