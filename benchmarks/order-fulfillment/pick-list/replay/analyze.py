"""Verify replay samples against the frozen workload and summarize executor work below LIMIT."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit import audit_run
from workload import freeze


def plan_nodes(node):
    """Walk EXPLAIN ANALYZE plan nodes without assuming a fixed number of wrappers."""
    yield node
    for child in node.get('Plans', []):
        yield from plan_nodes(child)


def summarize_plan(file, relation='cohesive_orders'):
    """Return order access and blocking-sort input counts; EXPLAIN rows are per-loop averages."""
    explain = json.loads(file.read_text())[0]
    nodes = list(plan_nodes(explain['Plan']))
    order, = [n for n in nodes if n.get('Relation Name') == relation]
    limit = next(n for n in nodes if n['Node Type'] == 'Limit' and any(child is order for child in plan_nodes(n)))
    # A sort inside a single candidate's eligibility subplan does not block the queue.
    sort = next((n for n in plan_nodes(limit) if n['Node Type'] in ('Sort', 'Incremental Sort')
                 and any(child is order for child in plan_nodes(n))), None)
    return dict(orderAccess=order['Node Type'], orderIndex=order.get('Index Name'),
                orderRowsPerLoop=order['Actual Rows'], rejectedPerLoop=order.get('Rows Removed by Filter', 0),
                orderLoops=order['Actual Loops'], returned=limit['Actual Rows'],
                sortInput=sort['Plans'][0]['Actual Rows'] if sort else None)


def audit(folder, pages):
    """Require the full trace and classify HTTP errors separately from complete-page mismatches."""
    counts = Counter()
    visited = {'read': set(), 'write': set()}
    with gzip.open(folder / 'samples.jsonl.gz', 'rt') as stream:
        for line in stream:
            kind, index, _, _, observed = json.loads(line)
            counts[kind] += 1
            if kind in visited:
                if index in visited[kind]:
                    raise ValueError(f'{kind} {index} repeated')
                visited[kind].add(index)
            expected = pages[f'L{index % 32:02}']
            if kind == 'write':
                if observed != expected[1 + index // 32 % 4]:
                    raise ValueError(f'trace mismatch at write {index}')
            elif observed.startswith('error:'):
                counts[kind+'Errors'] += 1
            elif observed not in expected:
                counts[kind+'WrongHashes'] += 1
    if visited['read'] != set(range(19200)) or visited['write'] != set(range(6000)):
        raise ValueError(f'Incomplete workload: {counts}')
    return dict(counts)


def summarize(root, arm='cohesive'):
    """Summarize all measured trials including failed service-level objectives."""
    pages = freeze()['pages']
    result = {}
    for folder in sorted(root.iterdir()):
        if not folder.is_dir():
            continue
        with (folder / 'report.json').open() as stream:
            report = json.load(stream)
        failure = folder / 'failure.json'
        result[folder.name] = dict(
            qualification=json.loads(failure.read_text()) if failure.exists() else 'passed',
            raw=audit(folder, pages),
            metrics={k: v for k, v in report.items() if k != 'errors'},
            plans={file.stem: summarize_plan(file, 'orders' if arm == 'ef' else 'cohesive_orders') for label in ('initial', 'shortage')
                   for file in folder.glob(f'*-{label}.json')})
    return result


def require_ranked(results, arm='cohesive'):
    """Check every paired plan against the frozen initial and shortage candidate counts."""
    expected = {f'{scale}-{rep}-{arm}' for scale in (100000, 1000000) for rep in (1, 2, 3)}
    if set(results) != expected:
        raise ValueError('Expected three repetitions at each scale')
    for trial, evidence in results.items():
        for label, rejected in [('initial', 0), ('shortage', 8)]:
            for query in ('sql', 'typed'):
                plan = evidence['plans'][f'{query}-{label}']
                if (plan['returned'], plan['orderIndex'], plan['orderLoops'], plan['orderRowsPerLoop'],
                    plan['rejectedPerLoop'], plan['sortInput']) != (50, 'pick_queue', 1, 50, rejected, None):
                    raise AssertionError(f'{trial}/{query}-{label}: unexpected candidate scan: {plan}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--require-ranked', action='store_true')
    parser.add_argument('--audit-p99', action='store_true', help='Recompute both p99s from the raw HTTP trace')
    parser.add_argument('--arm', choices=('ef', 'cohesive'), default='cohesive')
    args = parser.parse_args()
    results = summarize(args.root, args.arm)
    if args.require_ranked:
        require_ranked(results, args.arm)
    if args.audit_p99:
        golden = freeze()
        for trial in results:
            audit_run(args.root / trial, golden)
    print(json.dumps(results, indent=2))
