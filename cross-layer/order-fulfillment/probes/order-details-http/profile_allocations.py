"""Collect or replay native allocation and concurrent runs on pinned binaries."""

import argparse
from functools import partial
from pathlib import Path

from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details import (
    basket,
    basket_latency,
    basket_tail,
    basket_variability,
    delivery,
    matrix,
    pagination,
    rotation,
    sibling_indexes,
    update_tail,
    writes,
)
from cohesive_evals.order_details.build import Builder
from cohesive_evals.order_details.load import (
    concurrent,
    concurrent_summary,
    expected_hosts,
    trace_summary,
    traces,
)
from cohesive_evals.order_details.profiles import Profiles

HERE = Path(__file__).resolve().parent


def main():
    """Collect one allocation study or verify the published evidence offline."""
    profiles = {
        "context": Profiles.context,
        "rebind": Profiles.rebind,
        "scope": Profiles.scope,
        "principal": Profiles.principal,
        "stalls": Profiles.stalls,
        "placement": Profiles.placement,
        "paced": Profiles.paced,
        "pooling": Profiles.pooling,
    }
    diagnostics = {
        "writes": (writes.collect, writes.summarize),
        **{
            name: (
                partial(writes.collect_reuse, study=name),
                partial(writes.reuse_summary, study=name),
            )
            for name in matrix.WRITER_CONTROLS
        },
        "write-execution": (writes.collect_execution, writes.execution_summary),
        "write-state": (writes.collect_state, writes.state_summary),
        "write-pair-map": (
            partial(writes.collect_state, pair=True),
            partial(writes.state_summary, pair=True),
        ),
        "update-tail": (update_tail.collect, update_tail.summarize),
        **{
            f"{study}-tail": (
                partial(update_tail.collect, study=study),
                partial(update_tail.summarize, study=study),
            )
            for study in update_tail.MATCHED_STUDIES
        },
        "update-reverse": (
            update_tail.reverse,
            partial(update_tail.summarize, reverse_order=True),
        ),
        **{
            f"{name}-{diagnostic}": (
                partial(collect_pair, revisions=pair),
                partial(replay_pair, revisions=pair),
            )
            for name, pair in basket_tail.COMPARISONS.items()
            for diagnostic, collect_pair, replay_pair in (
                ("adapters", basket_tail.collect_adapters, basket_tail.adapter_summary),
                ("tail", basket_tail.collect, basket_tail.summarize),
            )
        },
        "basket-parameters": (
            partial(
                basket_variability.collect_statement,
                provider=basket_variability.WITH_SQL,
            ),
            partial(
                basket_variability.summarize_statement,
                provider=basket_variability.WITH_SQL,
            ),
        ),
        "basket-decoder-adapters": (
            partial(
                basket_variability.collect_statement,
                provider=basket_variability.WITH_SQL,
                same_statement=True,
            ),
            partial(
                basket_variability.summarize_statement,
                provider=basket_variability.WITH_SQL,
                same_statement=True,
            ),
        ),
        "sibling-indexes": (sibling_indexes.collect, sibling_indexes.summarize),
        "sibling-cost": (
            partial(basket_latency.collect, probes=basket_latency.SIBLING_PROBES),
            partial(basket_latency.summarize, probes=basket_latency.SIBLING_PROBES),
        ),
        "basket-wire": (
            partial(basket_latency.collect, probes=basket_latency.WIRE_PROBES),
            partial(basket_latency.summarize, probes=basket_latency.WIRE_PROBES),
        ),
        "basket-direct-limit": (
            partial(basket_latency.collect, probes=basket_latency.DIRECT_LIMIT),
            partial(basket_latency.summarize, probes=basket_latency.DIRECT_LIMIT),
        ),
        "basket-execute": (
            partial(basket_latency.collect, probes=basket_latency.EXECUTION_PROBES),
            partial(basket_latency.summarize, probes=basket_latency.EXECUTION_PROBES),
        ),
        "basket-decoder": (
            partial(basket_latency.collect, probes=basket_latency.DECODER_PROBES),
            partial(basket_latency.summarize, probes=basket_latency.DECODER_PROBES),
        ),
        "basket-two-slots": (
            partial(basket_latency.collect, probes=basket_latency.TWO_SLOTS),
            partial(basket_latency.summarize, probes=basket_latency.TWO_SLOTS),
        ),
        "basket-statement": (
            basket_variability.collect_statement,
            basket_variability.summarize_statement,
        ),
        "basket-variability": (
            basket_variability.collect,
            basket_variability.summarize,
        ),
        "basket-p50": (basket.collect, basket.summarize),
        "basket-allocations": (basket.collect_allocations, basket.allocation_summary),
        "basket-allocation-repeat": (
            basket.repeat_allocations,
            basket.repeated_allocation_summary,
        ),
        "basket-cost": (basket.collect_cost, basket.cost_summary),
        "basket-latency": (basket_latency.collect, basket_latency.summarize),
        "basket-reader": (
            partial(basket_latency.collect, probes=basket_latency.READER_PROBES),
            partial(basket_latency.summarize, probes=basket_latency.READER_PROBES),
        ),
        "matrix-repeat": (matrix.repeat_matrix, matrix.repeat_summary),
        **{
            study: (
                partial(matrix.collect_authoring, study=study),
                partial(matrix.authoring_summary, study=study),
            )
            for study in matrix.AUTHORING_PATCHES
        },
        **{
            study: (
                rotation.collect_reverse
                if study == "tail-reverse"
                else partial(pagination.collect_probe, study=study),
                partial(rotation.summarize, study=study),
            )
            for study in pagination.ROTATION_STUDIES
        },
        "page-reader": (
            partial(pagination.collect_probe, study="page-reader"),
            pagination.summarize_reader,
        ),
        **{
            study: (
                partial(pagination.collect_probe, study=study),
                partial(pagination.summarize_sizes, study=study),
            )
            for study in pagination.SIZE_CONTROLS
        },
        "integers": (pagination.collect_integers, delivery.summarize_integers),
        "buffers": (pagination.collect_buffers, delivery.summarize_buffers),
        "retained": (matrix.collect_retained, matrix.retained_summary),
        "retained-untiered": (matrix.collect_untiered, matrix.untiered_summary),
        "socket": (delivery.collect, delivery.summarize),
        **{
            study: (
                partial(pagination.collect_probe, study=study),
                partial(pagination.summarize_projection, study=study),
            )
            for study in pagination.PROJECTION_PROBES
        },
        **{
            study: (
                partial(pagination.collect_probe, study=study),
                partial(delivery.summarize_returns, study=study),
            )
            for study in pagination.RETURN_STUDIES
        },
        **{
            study: (
                partial(pagination.collect_probe, study=study),
                partial(pagination.summarize_cost, study=study, phases=counters),
            )
            for study, counters in (
                ("page-fields", pagination.FIELD_COUNTERS),
                ("page-wire", pagination.WIRE_COUNTERS),
                ("page-tail", pagination.WIRE_COUNTERS),
            )
        },
        **{
            study: (
                partial(pagination.collect_probe, study=study),
                partial(pagination.repeated_crossover, study=study),
            )
            for study in (*pagination.PAGE_STUDIES, *pagination.COLLECTION_STUDIES)
        },
        "project-cross": (
            partial(pagination.collect_probe, study="project-cross"),
            partial(pagination.repeated_crossover, study="project-cross"),
        ),
        "loop-pair": (pagination.collect_loop_pair, pagination.summarize_loop_pair),
        "page-finish": (pagination.collect_finish, pagination.summarize_finish),
        "finish-cross": (
            pagination.collect_finish_cross,
            pagination.summarize_finish_cross,
        ),
        "fold-cross": (pagination.collect_fold_cross, pagination.summarize_fold_cross),
        "page-cross": (pagination.collect_page_cross, pagination.summarize_page_cross),
        "page-cost": (pagination.collect_page_cost, pagination.summarize_page_cost),
        "decode-cross": (
            pagination.collect_decode_cross,
            pagination.summarize_decode_cross,
        ),
        "pool-read": (pagination.collect_pool_read, delivery.summarize_pool_read),
        "pool-cross": (pagination.collect_pool_cross, pagination.summarize_pool_cross),
        "page-session": (pagination.collect_sessions, delivery.summarize_sessions),
        "pagination": (pagination.collect, pagination.summarize),
        "command": (pagination.collect_command, delivery.summarize_command),
        "text-pair": (pagination.collect_text_pair, delivery.summarize_text_pair),
        "text-read": (pagination.collect_text_read, delivery.summarize_text_read),
        "text-cross": (pagination.collect_text_cross, pagination.summarize_text_cross),
        "row-loop": (pagination.collect_row_loop, delivery.summarize_row_loop),
        "row-cross": (pagination.collect_row_cross, pagination.summarize_row_cross),
        "command-cross": (
            pagination.collect_command_cross,
            pagination.summarize_command_cross,
        ),
        "crossover": (pagination.collect_crossover, pagination.summarize_crossover),
        "decoder": (pagination.collect_decoder, pagination.summarize_decoder),
        "scalars": (pagination.collect_scalars, pagination.summarize_scalars),
        "materialization": (
            matrix.collect_materialization,
            matrix.materialization_summary,
        ),
    }
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "root",
        type=Path,
        help="Archive, original adapter work directory for basket-variability, paired client root for basket tail and adapter comparisons, paired concise builds for update-tail, paired explicit builds for insert-tail, optimistic-tail, transaction-tail, typed-insert-tail siblings-tail, sibling-join-tail or sibling-indexes, original update-tail work directory for update-reverse, original matrix work directory for matrix-repeat or any write-* control, original tail-rotation work directory for tail-reverse, existing retained capture directory for retained-untiered, SDK checkout for matrix, siblings or a page diagnostic, or prepared workspace (--queued for context, --rebind for rebind, scope or principal, principal workspace for stalls or pooling, stalls workspace for placement or paced, --allocation otherwise)",
    )
    parser.add_argument(
        "--work", type=Path, help="Fresh diagnostic directory outside the checkout"
    )
    parser.add_argument(
        "--study",
        choices=("traces", "concurrent", "matrix", "siblings", *diagnostics, *profiles),
    )
    parser.add_argument(
        "--sdk",
        type=Path,
        help="SDK checkout for a fresh context, scope or principal run",
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        help="Verified archive for performance checks or matching matrix for a diagnostic profile",
    )
    parser.add_argument(
        "--revision", help="SDK commit for a fresh matrix run (defaults to HEAD)"
    )
    args = parser.parse_args()
    if args.revision and (args.study != "matrix" or not args.work):
        parser.error("--revision requires a fresh matrix collection")
    root = args.root.resolve()
    if args.baseline and args.study not in (
        "matrix",
        "pooling",
        "siblings",
        *diagnostics,
    ):
        parser.error(
            "--baseline requires --study matrix, siblings, a matrix diagnostic or pooling"
        )
    if args.study in ("matrix", "siblings", *diagnostics):
        if args.sdk:
            parser.error(
                "Pass the SDK checkout as root when collecting a matrix or profile"
            )
        source = HERE / "matrix"
        if args.study != "matrix" and not args.baseline:
            parser.error("Use --baseline to select the matching matrix archive")
        if args.work:
            work = args.work.resolve()
            if work.is_relative_to(HERE.parents[3]):
                parser.error("Choose an external directory")
            work.mkdir()
            if args.study in diagnostics:
                collect, _ = diagnostics[args.study]
                root = collect(source, root, work, args.baseline)
            elif args.study == "siblings":
                matrix.profile(source, root, work, args.baseline)
                root = work
            else:
                root = matrix.collect(
                    source, root, work, revision=args.revision or "HEAD"
                )
        if args.study in diagnostics:
            _, summarize = diagnostics[args.study]
            result = summarize(root, source, args.baseline)
            if args.work:
                dump(root / "summary.json", result)
            elif result != read_json(root / "summary.json"):
                raise ValueError(f"Stale {args.study} profile")
            print(f"Verified {args.study} profile")
        elif args.study == "siblings":
            print(
                matrix.profile_summary(
                    read_json(root / "profile.json"), source, args.baseline
                )
            )
        else:
            result = matrix.replay(root, source)
            if args.baseline:
                matrix.regression_checks(matrix.replay(args.baseline, source), result)
            print("Verified matrix study")
        return
    if args.study in profiles:
        uses_prepared = args.study in (
            "stalls",
            "rebind",
            "placement",
            "paced",
            "pooling",
        )
        if uses_prepared and args.sdk:
            parser.error("Use the prepared workspace without --sdk")
        if not uses_prepared and bool(args.work) != bool(args.sdk):
            parser.error(
                f"Collect {args.study} with both --work and --sdk, or omit both to replay"
            )
        runner = Profiles(
            Builder(HERE, HERE.parents[1] / "conditions"),
            args.sdk.resolve() if args.sdk else None,
        )
        compare = profiles[args.study]
        if args.work:
            work = args.work.resolve()
            if work.is_relative_to(HERE.parents[3]):
                parser.error("Choose an external directory")
            work.mkdir()
            compare(runner, work, root)
        else:
            compare(runner, root)
        if args.baseline:
            runner.pooling(args.baseline)
            matrix.regression_checks(
                read_json(args.baseline / "native/summary.json"),
                read_json((work if args.work else root) / "native/summary.json"),
                http=True,
            )
        print(f"Verified {args.study} study")
        return
    if args.sdk:
        parser.error("--sdk requires --study context, scope or principal")
    if bool(args.work) != bool(args.study):
        parser.error("Use --work with --study for fresh collections")
    if args.work:
        work = args.work.resolve()
        if work.is_relative_to(HERE.parents[3]):
            parser.error("Choose an external directory")
        hosts = expected_hosts(root / "results")
        work.mkdir()
        if args.study == "traces":
            traces(root, work, hosts, HERE / "cpu/Stacks")
        else:
            concurrent(root, work, hosts, HERE / "allocation/Client")
    else:
        hosts = expected_hosts(root)
        work = root
    for name, summary in (
        ("traces", trace_summary),
        ("concurrent", concurrent_summary),
    ):
        if args.study and args.study != name:
            continue
        folder = work / name
        values = summary(folder, hosts)
        if args.work:
            dump(folder / "summary.json", values)
        elif read_json(folder / "summary.json") != values:
            raise ValueError(f"Stale {name} summary")
        print(name, "verified")


if __name__ == "__main__":
    main()
