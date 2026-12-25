"""Inspect live outbox rows independently on fresh copies of the C2 assignment databases."""

from dataclasses import replace
import json
import re

from run_publication import c2, c3, dump, prior, read_json


def events(db):
    """Read the committed log and delivery identity index without invoking SDK readers."""
    scalar = prior.i8.intake.scalar
    table = scalar(db, """
        SELECT tablename FROM pg_tables WHERE schemaname='public'
        AND tablename ~ '^changes_[0-9a-f]{32}_commits$'
    """)
    if not re.fullmatch("changes_[0-9a-f]{32}_commits", table):
        raise ValueError("Expected exactly one publication log")
    index = table.removesuffix("commits") + "emissions"
    return json.loads(scalar(db, f"""
        SELECT coalesce(jsonb_agg(jsonb_build_object(
            'sequence', sequence, 'id', emission_id, 'commit', convert_from(content,'UTF8')::jsonb)
            ORDER BY sequence), '[]'::jsonb)
        FROM public.{table} FULL JOIN public.{index} USING (sequence)
    """))


def verify(first, second, out):
    """Commit real assignments, restart each host and repeat the assignment against retained state."""
    grade = read_json(out / "result.json")
    work = out / "reference"
    if grade["kind"] != "passed" or grade["source"] != c2.parent.digest(work):
        raise ValueError("Expected the passing C3 publication source")
    keys = read_json(first / "handoff.json")["keys"]
    key = keys[prior.i8.POST]
    parent = c3.inputs(second, "cohesive")
    results = {}
    with c2.compiled(work, "cohesive") as (host, runtime, tokens):
        args = ("env", "AMENDMENT_POLICY=" + json.dumps(c3.policy("base")), *runtime.program)
        runtime = replace(runtime, program=args)
        for case in prior.CASES:
            archive = parent["runs"][str(case.current)]["archive"]
            predicted = prior.expected(key, case)
            with c2.parent.carried_database(host, second / f"r{case.current}.dump", archive) as db:
                with c2.running(host, runtime, case.current):
                    c3.require(case.label + "/initial", events(db), [])
                    prior.execute(host, tokens, keys, case, predicted)
                    rows = events(db)
                    fact = check_event(rows, predicted, case.label)
                with c2.running(host, runtime, case.current):
                    c3.require(case.label + "/reopen", events(db), rows)
                    path = c2.i7.oracle.path(key) + "/warehouse"
                    requested = prior.decision(case.revision)["requested"]
                    status = c2.c1.assign(host, tokens[case.viewer], path, requested)
                    c3.require(case.label + "/retry", status, 204)
                    c3.require(case.label + "/unchanged-log", events(db), rows)
                results[case.label] = dict(event=fact, restartRetry=status, unchanged=True)
    return dict(source=grade["source"], cases=results)


def check_event(rows, expected, label):
    """Check the persisted envelope and identity index against the scheduled input and starting state."""
    start = expected["before"]["warehouse"]
    end = expected["after"]["warehouse"]
    c3.require(label + "/count", len(rows), int(start != end))
    if start == end:
        return None
    row, = rows
    envelopes = row["commit"]["envelopes"]
    c3.require(label + "/envelopes", len(envelopes), 1)
    event, = envelopes
    context = event["context"]
    c3.require(label + "/indexed", bool(row["id"]), True)
    c3.require(label + "/id", context["emissionId"], row["id"])
    c3.require(label + "/subject", context["origin"]["entity"]["entityId"], expected["orderId"])
    c3.require(label + "/transition", context["origin"]["definition"]["definitionId"], "intake/assign")
    contract = event["contract"]["definition"]
    c3.require(label + "/event", contract["definitionId"], "shape.entity.example/intake/events/warehouse-change")
    c3.require(label + "/revision", contract["revisionId"], "1")
    fact = {name: value["$value"] for name, value in event["payload"]["value"]["$value"].items()}
    c3.require(label + "/payload", fact, dict(Partner=expected["partner"], From=start, To=end))
    return dict(emission=row["id"], payload=fact)


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    dump(args.out / "published.json", verify(args.first, args.second, args.out))
