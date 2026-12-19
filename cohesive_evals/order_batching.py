"""Collect or verify interleaved PostgreSQL creation batches against EF Core and Npgsql."""

import argparse
import json
import shutil
from dataclasses import dataclass, replace
from enum import Enum, auto
from itertools import pairwise
from pathlib import Path
from statistics import median

from cohesive_evals import (
    order_budgets,
    order_fairness,
    order_isolation,
    order_mixed,
    order_multi,
    order_pool,
    order_races,
    order_read_write,
    order_saturation,
    order_tail,
    order_width,
)
from cohesive_evals import order_handoff as gate
from cohesive_evals import order_placement as placement
from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details import matrix
from cohesive_evals.order_details.experiments import ADAPTER
from cohesive_evals.order_details.load import build_output, percentile
from cohesive_evals.paired import TRIALS, compare
from cohesive_evals.runtime import run

SCHEDULES = {"ordinary": False, "expanded": True}
METRICS = ("cpuUs", *gate.METRICS)
PHASES = (
    "lockingUs",
    "writesUs",
    "otherTransactionUs",
    "outsideUs",
    "transactionUs",
    "cycleUs",
)


class TailProfile(Enum):
    """Identify the short crossover or the longer balanced single-client probe."""

    CROSSOVER = auto()
    VARIABILITY = auto()


class EvidenceProfile(Enum):
    """Distinguish repeated reads of warm evidence from first access to fresh decisions."""

    JSON = auto()
    PREPARED = auto()
    TRACE_STAGES = auto()
    TRACE_PAIR = auto()


@dataclass(frozen=True)
class Study:
    """Pin an implementation, its matched control and its physical command contract."""

    folder: str
    revision: str
    control: str
    strategies: dict[str, str]
    commands: dict[str, int]
    overlays: tuple[str, ...] = ()
    timed_commands: bool = False
    sdk_patches: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    rule_checks: dict[str, dict[str, str]] | None = None
    reference: str = "ef"
    reference_peer: str | None = None
    evidence_arms: tuple[str, ...] = ()
    tail: TailProfile | None = None
    trials: tuple[str, ...] = TRIALS
    reader: EvidenceProfile | None = None
    repeat_of: str | None = None
    server_args: tuple[str, ...] = ()
    two_line: order_multi.Schedule | None = None
    order_commands: bool = False
    grouped_updates: bool = False
    ordered_limit: int = order_width.CREATION_LIMIT
    mixed: order_mixed.Schedule | order_races.Launch | None = None

    @property
    def scenarios(self):
        """Choose the workloads for a diagnostic or the full native schedule."""
        if self.two_line:
            return self.two_line.scenarios
        if isinstance(self.mixed, order_races.Launch):
            return order_races.SCENARIOS
        if self.mixed:
            return order_mixed.SCENARIOS
        if self.tail:
            return tuple(case for case in placement.SCENARIOS if case[0] == "single")
        if self.timed_commands:
            return tuple(case for case in placement.SCENARIOS if case[0] == "contended")
        return placement.SCENARIOS

    @property
    def schedules(self):
        """Profiles record individual command clocks separately from ordinary throughput."""
        if self.mixed or self.two_line:
            return {"validated": True}
        if self.tail == TailProfile.VARIABILITY:
            return {"profile": True}
        return {"profile": False} if self.timed_commands or self.reader else SCHEDULES


CREATIONS = Study(
    "batching",
    "7bed98c3ba68e29b9bc06819ad0f1566d9fb5775",
    "serial",
    {"sdk": "Batched", "serial": "BindAtomic", "ef": "EF Core", "csharp": "Npgsql"},
    {"sdk": 4, "serial": 6, "ef": 3, "csharp": 6},
)
LOCKED = Study(
    "locked",
    "a749c9799e0a891d3e3c50cda731a130e8833e02",
    "creates",
    {
        "sdk": "LockedUpdateAndCreations",
        "creates": "IndependentCreations",
        "ef": "EF Core",
        "csharp": "Npgsql",
    },
    {"sdk": 3, "creates": 4, "ef": 3, "csharp": 6},
    ("locked/locked.patch",),
)


PRIMARY = Study(
    "primary",
    "121f555d48c9f016d277536ba5447449456a5b82",
    "guarded",
    {
        "sdk": "LockedUpdateAndPrimaryKeyCreations",
        "guarded": "LockedUpdateAndCreations",
        "ef": "EF Core",
        "csharp": "Npgsql",
    },
    {"sdk": 3, "guarded": 3, "ef": 3, "csharp": 6},
    (*LOCKED.overlays, "primary/primary.patch"),
)


RESULT = replace(
    PRIMARY, folder="result", revision="56d9223a540880cfec4b7dce818f2075cddbd657"
)
ACTIVATION = replace(
    RESULT, folder="activation", revision="13ff2f5008595a4a04c0841c166525a0880862eb"
)
TRANSITION_TRACE = replace(
    ACTIVATION,
    folder="transition-trace",
    revision="ecc5c3e307f7c5456e0ef4883af79ee078a5d89c",
)
FIRST_PREFIX = replace(
    TRANSITION_TRACE,
    folder="process-prefix-first",
    revision="7a507b6c68bd88d976d912d29086b18cef1e9035",
)
PROCESS_PREFIX = replace(
    TRANSITION_TRACE,
    folder="process-prefix",
    revision="17570d3beaa1c20117b6823a41ef5060a5d1c532",
)
# Expected outcomes are independent of the .NET implementations and their traces.
PLACEMENT_RULES = {
    "missing-before-debit": "Missing",
    "negative-before-stale": "Rejected",
    "insufficient-before-stale": "Rejected",
    "revision-mismatch": "Stale",
    "exact-stock": "Placed",
    "replay-before-debit": "Replay",
    "conflict-before-debit": "Conflict",
    "empty-before-stale": "Rejected",
    "initial-order": "Placed",
    "other-sku": "Conflict",
    "missing-before-replay": "Missing",
    "hold-collision": "Conflict",
}
ENTITY_RULES = {**PLACEMENT_RULES, "blank-id": "InvalidKey", "blank-sku": "InvalidKey"}
DOMAIN = Study(
    "domain",
    PROCESS_PREFIX.revision,
    "domain",
    {
        "sdk": PROCESS_PREFIX.strategies["sdk"],
        "domain": "EF Core domain model",
        "ef": "EF Core",
        "csharp": "Npgsql",
    },
    {"sdk": 3, "domain": 3, "ef": 3, "csharp": 6},
    (*PROCESS_PREFIX.overlays, "domain/domain.patch"),
    sources=("domain/Placement.cs", "domain/RuleChecks.cs"),
    rule_checks={
        "sdk": ENTITY_RULES,
        "domain": {
            **ENTITY_RULES,
            "foreign-tenant": "UnauthorizedAccessException",
            "different-id": "InvalidDataException",
            "missing-status": "ArgumentNullException",
        },
        "ef": PLACEMENT_RULES,
        "csharp": PLACEMENT_RULES,
    },
)
EF_EVIDENCE = Study(
    "ef-evidence",
    DOMAIN.revision,
    "evidence",
    {
        "sdk": DOMAIN.strategies["sdk"],
        "evidence": "EF Core domain with evidence",
        "domain": DOMAIN.strategies["domain"],
        "csharp": "Npgsql",
    },
    {"sdk": 3, "evidence": 3, "domain": 3, "csharp": 6},
    (*DOMAIN.overlays, "ef-evidence/receipt.patch"),
    sources=(*DOMAIN.sources, "ef-evidence/Evidence.cs"),
    rule_checks={
        arm: {
            **DOMAIN.rule_checks["domain" if arm == "evidence" else arm],
            "event-collision": "Conflict",
        }
        for arm in ("sdk", "domain", "evidence", "csharp")
    },
    reference="domain",
    evidence_arms=("sdk", "evidence"),
)
SINGLE_TAIL = replace(
    EF_EVIDENCE,
    folder="single-tail",
    overlays=(*EF_EVIDENCE.overlays, "single-tail/clock.patch"),
    tail=TailProfile.CROSSOVER,
    trials=(*TRIALS, "fourth", "fifth", "sixth"),
)
EF_REPEAT = replace(EF_EVIDENCE, folder="ef-repeat", repeat_of=EF_EVIDENCE.folder)
PREPARED_EVIDENCE = replace(
    EF_EVIDENCE,
    folder="decode",
    revision="035d5d1ab696320080452a756e0814ee9cd4632e",
    overlays=(*EF_EVIDENCE.overlays, "decode/prepared.patch"),
)
TRACE_VIEW = replace(
    PREPARED_EVIDENCE,
    folder="traversal",
    revision="0d1891bf8bf4f22481e00ca91602a0d73944952b",
    overlays=(*PREPARED_EVIDENCE.overlays, "traversal/view.patch"),
)
MIXED = replace(
    TRACE_VIEW,
    folder="mixed",
    revision="06c362d403972716a1c4820945770b8c01b76422",
    overlays=(*TRACE_VIEW.overlays, "mixed/driver-mixed.patch"),
    sources=(*TRACE_VIEW.sources, "mixed/Mixed.cs"),
    mixed=order_mixed.Schedule.FIXED,
)
MIXED_ROTATED = replace(
    MIXED,
    folder="mixed-rotated",
    overlays=(*MIXED.overlays, "mixed/rotate.patch"),
    mixed=order_mixed.Schedule.ROTATED,
)
MIXED_END = replace(
    MIXED_ROTATED,
    folder="mixed-end",
    overlays=(*MIXED_ROTATED.overlays, "mixed/end-read.patch"),
    strategies={
        **MIXED_ROTATED.strategies,
        "domain": "EF Core with evidence and read-only commit",
    },
    mixed=order_mixed.Schedule.TRANSACTION_END,
)
UNWRITTEN_REVISION = "48c5a144bb6355756f8072551ca2596408590a13"


def unwritten(base, folder):
    """Enable rollback for the SDK while keeping existing native control arms."""
    return replace(
        base,
        folder=folder,
        revision=UNWRITTEN_REVISION,
        overlays=(*base.overlays, "unwritten/rollback.patch"),
    )


def paired_completion(base, folder):
    """Replace unjournaled EF with the same SDK using its default commit policy."""
    candidate = unwritten(base, folder)
    labels = ("sdk", "commit", "evidence", "csharp")
    return replace(
        candidate,
        reference="commit",
        reference_peer="sdk",
        strategies={
            "sdk": "RollbackIfUnwritten",
            "commit": "Commit",
            "evidence": base.strategies["evidence"],
            "csharp": base.strategies["csharp"],
        },
        commands={
            key: base.commands["sdk" if key == "commit" else key] for key in labels
        },
        rule_checks={
            key: base.rule_checks["sdk" if key == "commit" else key] for key in labels
        },
        evidence_arms=("sdk", "commit", "evidence"),
        overlays=(*candidate.overlays, "unwritten/pair-sdk.patch"),
    )


ROLLBACK_FIXED = paired_completion(MIXED, "unwritten/fixed")
ROLLBACK_ROTATED = paired_completion(MIXED_ROTATED, "unwritten/rotated")
ROLLBACK_END = unwritten(MIXED_END, "unwritten/ends")
ROLLBACK_SUCCESS = unwritten(TRACE_VIEW, "unwritten/success")

STOCK_RACES = replace(
    ROLLBACK_FIXED,
    folder="races",
    revision="872fb7c19017e96eee6dd0b4f10dcf7722f6052c",
    sources=(*ROLLBACK_FIXED.sources, "races/StockRace.cs"),
    overlays=(*ROLLBACK_FIXED.overlays, "races/races.patch"),
    mixed=order_races.Launch.FIXED,
)
MULTI = Study(
    folder="multi",
    two_line=order_multi.Schedule.ORIGINAL,
    revision=STOCK_RACES.revision,
    control="ef",
    reference="csharp",
    strategies={"sdk": "Atomic", "ef": "EF Core", "csharp": "Npgsql"},
    commands={},
    sources=(*ROLLBACK_FIXED.sources, "multi/TwoLines.cs", "multi/RunPairs.cs"),
    overlays=(*ROLLBACK_FIXED.overlays, "multi/multi.patch"),
)
MULTI_WRITES = replace(
    MULTI,
    folder="multi-writes/matched",
    revision="ae983f88e13c5ec8156bcda7856c5c50bc67d398",
    two_line=order_multi.Schedule.CONTROL,
    strategies={
        "sdk": "Atomic",
        "serial": "Sequential",
        "ef": "EF Core",
        "csharp": "Npgsql",
    },
    overlays=(
        *MULTI.overlays,
        "multi-writes/control.patch",
        "multi-writes/retries.patch",
    ),
)
MULTI_BEFORE = replace(
    MULTI,
    folder="multi-writes/before",
    two_line=order_multi.Schedule.BEFORE,
    overlays=(*MULTI.overlays, "multi-writes/profile.patch"),
)
MULTI_AFTER = replace(
    MULTI_BEFORE,
    folder="multi-writes/after",
    two_line=order_multi.Schedule.AFTER,
    revision=MULTI_WRITES.revision,
)
PIPELINED = replace(
    MULTI_WRITES,
    folder="multi-pipeline/matched",
    revision="3bbfbe58fdfc19d9a37627e0e1f81dcbee00fc24",
    two_line=order_multi.Schedule.PIPELINED,
    strategies={
        "sdk": "Pipelined",
        "batched": "Batched",
        "ef": "EF Core",
        "csharp": "Npgsql",
    },
    overlays=(*MULTI_WRITES.overlays, "multi-pipeline/matched.patch"),
)
PIPELINE_REVERSED = replace(
    PIPELINED,
    folder="multi-pipeline/reverse",
    two_line=order_multi.Schedule.REVERSED,
    overlays=(*PIPELINED.overlays, "multi-pipeline/reverse.patch"),
)
PIPELINE_PROFILE = replace(
    PIPELINED,
    folder="multi-pipeline/profile",
    two_line=order_multi.Schedule.PIPELINE_PROFILE,
    overlays=(*MULTI_AFTER.overlays, "multi-pipeline/profile.patch"),
)
LOCK_PROFILE = replace(
    PIPELINED,
    folder="lock-time/initial",
    two_line=order_multi.Schedule.OCCUPANCY,
    strategies={
        arm: label for arm, label in PIPELINED.strategies.items() if arm != "csharp"
    },
    overlays=(*PIPELINED.overlays, "lock-time/clocks.patch"),
    sdk_patches=("lock-time/clocks-sdk.patch",),
    server_args=(
        "-c",
        "track_commit_timestamp=on",
        "-c",
        "shared_preload_libraries=pg_stat_statements",
        "-c",
        "pg_stat_statements.track_planning=on",
    ),
)
SELECTIVE = replace(
    PIPELINED,
    folder="lock-time/matched",
    revision="96027259ce2fdbfb81977ad7610cfcd7f1bdfd06",
    strategies=PIPELINED.strategies | {"sdk": "Selective", "batched": "Counted"},
    overlays=(*PIPELINED.overlays, "lock-time/control.patch"),
    sdk_patches=("lock-time/control-sdk.patch",),
)
SELECTIVE_REVERSED = replace(
    SELECTIVE,
    folder="lock-time/reverse",
    two_line=order_multi.Schedule.REVERSED,
    overlays=(*PIPELINE_REVERSED.overlays, "lock-time/control.patch"),
)
SELECTIVE_PROFILE = replace(
    LOCK_PROFILE,
    folder="lock-time/profile",
    revision=SELECTIVE.revision,
    strategies={
        arm: label for arm, label in SELECTIVE.strategies.items() if arm != "csharp"
    },
    overlays=(*LOCK_PROFILE.overlays, "lock-time/measured.patch"),
    sdk_patches=(
        *SELECTIVE.sdk_patches,
        "lock-time/clock-context.patch",
        *LOCK_PROFILE.sdk_patches,
    ),
)
FINISH_INITIAL = replace(
    PIPELINED,
    revision=SELECTIVE.revision,
    folder="finish/initial",
    strategies={"sdk": "Pipelined", "batched": "Batched"},
    two_line=order_multi.Schedule.FINISH,
    overlays=(*PIPELINED.overlays, "finish/stages.patch"),
    sdk_patches=("finish/stages-sdk.patch",),
)
LEAF = replace(
    PIPELINED,
    revision="30290601388092e1759814b741e26109ec86f9d8",
    folder="finish/matched",
    strategies=PIPELINED.strategies | {"sdk": "Selected", "batched": "Indexed"},
    overlays=(*PIPELINED.overlays, "finish/index.patch"),
    sdk_patches=("finish/index-sdk.patch",),
)
LEAF_REVERSED = replace(
    LEAF,
    folder="finish/reverse",
    two_line=order_multi.Schedule.REVERSED,
    overlays=(*PIPELINE_REVERSED.overlays, "finish/index.patch"),
)
FINISH_PROFILE = replace(
    FINISH_INITIAL,
    revision=LEAF.revision,
    folder="finish/profile",
    strategies={arm: LEAF.strategies[arm] for arm in FINISH_INITIAL.strategies},
    overlays=(*FINISH_INITIAL.overlays, "finish/stage-index.patch"),
    sdk_patches=(*FINISH_INITIAL.sdk_patches, *LEAF.sdk_patches),
)
OVERLAP = replace(
    PIPELINED,
    folder="overlap/forward",
    revision="d3e74a51366840a2c49f66107dc308ada6ae72aa",
    two_line=order_multi.Schedule.OVERLAP,
    overlays=(*PIPELINED.overlays, "overlap/driver.patch"),
)
OVERLAP_REVERSED = replace(
    OVERLAP,
    folder="overlap/reverse",
    two_line=order_multi.Schedule.OVERLAP_REVERSED,
    overlays=(*OVERLAP.overlays, "overlap/reverse.patch"),
)
POPULAR_INITIAL = replace(
    OVERLAP,
    folder="popular/initial",
    strategies=LOCK_PROFILE.strategies,
    two_line=order_multi.Schedule.POPULAR_INITIAL,
    overlays=(*OVERLAP.overlays, "popular/popular.patch"),
    sdk_patches=(
        "lock-time/clock-context.patch",
        "lock-time/clocks-sdk.patch",
        "popular/popular-sdk.patch",
    ),
    server_args=LOCK_PROFILE.server_args,
)
POPULAR = replace(
    OVERLAP,
    revision="eb5042a323823291e0c2a3f5352426b2a95df440",
    folder="popular/forward",
    strategies=OVERLAP.strategies | {"sdk": "Overlap", "batched": "Deferred"},
    overlays=(*OVERLAP.overlays, "popular/control.patch"),
    sdk_patches=("popular/control-sdk.patch",),
)
POPULAR_REVERSED = replace(
    POPULAR,
    folder="popular/reverse",
    two_line=order_multi.Schedule.OVERLAP_REVERSED,
    overlays=(*OVERLAP_REVERSED.overlays, "popular/control.patch"),
)
POPULAR_REPEAT = replace(
    POPULAR, folder="popular/repeat-forward", repeat_of="popular-forward"
)
POPULAR_REPEAT_REVERSED = replace(
    POPULAR_REVERSED, folder="popular/repeat-reverse", repeat_of="popular-reverse"
)
POPULAR_PROFILE = replace(
    POPULAR_INITIAL,
    revision=POPULAR.revision,
    folder="popular/profile",
    two_line=order_multi.Schedule.POPULAR,
    strategies={arm: POPULAR.strategies[arm] for arm in POPULAR_INITIAL.strategies},
    overlays=(*POPULAR_INITIAL.overlays, "popular/post.patch"),
    sdk_patches=(
        *POPULAR.sdk_patches,
        "lock-time/clock-context.patch",
        "lock-time/clocks-sdk.patch",
        "popular/shift-sdk.patch",
    ),
)
POPULAR_NATIVE = replace(
    OVERLAP, folder="popular/plain-forward", revision=POPULAR.revision
)
POPULAR_NATIVE_REVERSED = replace(
    OVERLAP_REVERSED, folder="popular/plain-reverse", revision=POPULAR.revision
)
TAIL_DELETE = replace(
    POPULAR_NATIVE,
    folder="popular-tail/reset",
    overlays=(*POPULAR_NATIVE.overlays, "popular-tail/reset.patch"),
)
TAIL_LENGTH = replace(
    POPULAR_NATIVE,
    folder="popular-tail/length",
    two_line=order_multi.Schedule.LENGTH,
    strategies={"sdk": "Pipelined", "ef": "EF Core"},
    overlays=(*POPULAR_NATIVE.overlays, "popular-tail/length.patch"),
)
TAIL_LENGTH_REVERSED = replace(
    TAIL_LENGTH,
    folder="popular-tail/length-reverse",
    two_line=order_multi.Schedule.LENGTH_REVERSED,
    overlays=(*TAIL_LENGTH.overlays, "popular-tail/reverse.patch"),
)
TAIL_PLANS = replace(
    POPULAR_NATIVE,
    folder="popular-tail/plans",
    two_line=order_multi.Schedule.RESET_PLANS,
    strategies={"sdk": "Pipelined", "ef": "EF Core"},
    overlays=(*POPULAR_NATIVE.overlays, "popular-tail/plans.patch"),
    server_args=LOCK_PROFILE.server_args,
)
TAIL_MATCHED = replace(
    POPULAR_NATIVE,
    folder="popular-tail/matched",
    revision="2211743361cfb29077646ad0a9dc427914d43532",
    strategies=POPULAR_NATIVE.strategies | {"sdk": "Compact", "batched": "Prior"},
    overlays=(*POPULAR_NATIVE.overlays, "popular-tail/compare.patch"),
    sdk_patches=("popular-tail/compare-sdk.patch",),
)
TAIL_REVERSED = replace(
    TAIL_MATCHED,
    folder="popular-tail/back",
    two_line=order_multi.Schedule.OVERLAP_REVERSED,
    overlays=(*POPULAR_NATIVE_REVERSED.overlays, "popular-tail/compare.patch"),
)
TAIL_REPEAT = replace(
    TAIL_MATCHED, folder="popular-tail/repeat-matched", repeat_of="tail-forward"
)
TAIL_REPEAT_REVERSED = replace(
    TAIL_REVERSED, folder="popular-tail/repeat-back", repeat_of="tail-reverse"
)
TAIL_CLOCKS = replace(
    TAIL_PLANS,
    folder="popular-tail/clocks",
    revision=TAIL_MATCHED.revision,
    two_line=order_multi.Schedule.COMPACT_PLANS,
    strategies={
        arm: label for arm, label in TAIL_MATCHED.strategies.items() if arm != "csharp"
    },
    overlays=(*TAIL_PLANS.overlays, "popular-tail/plan-compare.patch"),
    sdk_patches=TAIL_MATCHED.sdk_patches,
)
TAIL_CANDIDATE = replace(
    POPULAR_NATIVE, folder="popular-tail/candidate", revision=TAIL_MATCHED.revision
)
TAIL_CANDIDATE_REVERSED = replace(
    POPULAR_NATIVE_REVERSED,
    folder="popular-tail/candidate-reverse",
    revision=TAIL_MATCHED.revision,
)
SCARCITY = replace(
    POPULAR_NATIVE,
    folder="scarcity/forward",
    revision="a828e7d4d6d0eb159d88c02bde425d7e755e1ef5",
    two_line=order_multi.Schedule.SCARCITY,
    overlays=(*POPULAR_NATIVE.overlays, "scarcity/driver.patch"),
)
SCARCITY_REVERSED = replace(
    SCARCITY,
    folder="scarcity/reverse",
    two_line=order_multi.Schedule.SCARCITY_REVERSED,
    overlays=(*SCARCITY.overlays, "scarcity/reverse.patch"),
)
SPEC_ROOT = "scarcity/speculation"
SPEC_NATIVE = replace(
    SCARCITY,
    folder=f"{SPEC_ROOT}/plain",
    revision="b84837b105781971070a6c6df0a0095996347ba6",
)
SPEC_NATIVE_REVERSED = replace(
    SCARCITY_REVERSED,
    folder=f"{SPEC_ROOT}/plain-reverse",
    revision=SPEC_NATIVE.revision,
)


def preview_control(base, name):
    """Compare both scheduling policies in one binary, switching only between batches."""
    return replace(
        base,
        folder=f"{SPEC_ROOT}/{name}",
        strategies={**base.strategies, "sdk": "Adaptive", "batched": "Always"},
        overlays=(*base.overlays, f"{SPEC_ROOT}/control.patch"),
        sdk_patches=(f"{SPEC_ROOT}/control-sdk.patch",),
    )


def preview_profile(base, name):
    """Add synchronous allocation counters without using diagnostic timings for comparisons."""
    return replace(
        base,
        folder=f"{SPEC_ROOT}/{name}",
        two_line=order_multi.Schedule.PREVIEW,
        overlays=(*base.overlays, f"{SPEC_ROOT}/profile.patch"),
        sdk_patches=(*base.sdk_patches, f"{SPEC_ROOT}/profile-sdk.patch"),
    )


SPEC = preview_control(SPEC_NATIVE, "matched")
SPEC_REVERSED = preview_control(SPEC_NATIVE_REVERSED, "matched-reverse")
SPEC_REPEAT = replace(
    SPEC, folder=f"{SPEC_ROOT}/repeat-matched", repeat_of="spec-matched"
)
SPEC_REPEAT_REVERSED = replace(
    SPEC_REVERSED,
    folder=f"{SPEC_ROOT}/repeat-matched-reverse",
    repeat_of="spec-matched-reverse",
)
SPEC_COMPARISONS = {
    "matched": (SPEC, SPEC_REVERSED, SPEC_REPEAT_REVERSED, SPEC_REPEAT),
    "native": (SPEC_NATIVE, SPEC_NATIVE_REVERSED),
}
SPEC_INITIAL = preview_profile(SCARCITY, "initial")
SPEC_PROFILE = preview_profile(SPEC, "profile")
STOCK_TAIL = "scarcity/tail"
STOCK_COUNTERS = replace(
    SPEC_NATIVE,
    folder=f"{STOCK_TAIL}/tail-plans",
    strategies={k: v for k, v in SPEC_NATIVE.strategies.items() if k in ("sdk", "ef")},
    overlays=(*SPEC_NATIVE.overlays, f"{STOCK_TAIL}/counters.patch"),
    server_args=LOCK_PROFILE.server_args,
    two_line=order_multi.Schedule.STOCK_PLANS,
)
STOCK_PROTOTYPE = replace(
    SPEC_NATIVE,
    folder=f"{STOCK_TAIL}/direct",
    strategies={**SPEC_NATIVE.strategies, "sdk": "Commands", "batched": "Chain"},
    overlays=(*SPEC_NATIVE.overlays, f"{STOCK_TAIL}/direct.patch"),
    sdk_patches=(f"{STOCK_TAIL}/direct-sdk.patch",),
)
ORDERED = replace(
    SPEC_NATIVE,
    folder=f"{STOCK_TAIL}/ordered",
    revision="eae0ad175d834cbe1a40fc298aec1450bd940169",
    strategies={**SPEC_NATIVE.strategies, "sdk": "Ordered", "batched": "Pipelined"},
    overlays=(*SPEC_NATIVE.overlays, f"{STOCK_TAIL}/ordered.patch"),
)
ORDERED_REVERSE = replace(
    ORDERED,
    folder=f"{STOCK_TAIL}/ordered-reverse",
    two_line=SPEC_NATIVE_REVERSED.two_line,
    overlays=(*SPEC_NATIVE_REVERSED.overlays, f"{STOCK_TAIL}/ordered.patch"),
)
ORDERED_COUNTERS = replace(
    STOCK_COUNTERS,
    folder=f"{STOCK_TAIL}/ordered-plans",
    revision=ORDERED.revision,
    strategies={k: v for k, v in ORDERED.strategies.items() if k != "csharp"},
    overlays=(*STOCK_COUNTERS.overlays, f"{STOCK_TAIL}/ordered-counters.patch"),
)
ORDERED_REPEAT = replace(
    ORDERED, folder=f"{STOCK_TAIL}/again-ordered", repeat_of="stock-ordered"
)
ORDERED_REPEAT_REVERSE = replace(
    ORDERED_REVERSE,
    folder=f"{STOCK_TAIL}/again-ordered-reverse",
    repeat_of="stock-ordered-reverse",
)
ORDERED_RUNS = (ORDERED, ORDERED_REVERSE, ORDERED_REPEAT_REVERSE, ORDERED_REPEAT)
FLOW = replace(
    ORDERED,
    folder="flow/forward",
    revision="9af087cd2552649f43fffdf0fa8d4f9109017b36",
    two_line=order_multi.Schedule.TRAFFIC,
    overlays=(*ORDERED.overlays, "flow/traffic.patch"),
)
FAIRNESS = replace(
    FLOW,
    folder="flow/fairness",
    two_line=order_multi.Schedule.FAIRNESS,
    strategies={arm: FLOW.strategies[arm] for arm in ("sdk", "ef", "csharp")},
    overlays=(*FLOW.overlays, "flow/fairness.patch"),
)
QUANTITY = replace(
    FLOW,
    folder="quantity",
    two_line=order_multi.Schedule.QUANTITY,
    strategies=FAIRNESS.strategies,
    overlays=(*FLOW.overlays, "quantity/units.patch"),
)
WIDTH = replace(
    MULTI,
    folder="width",
    revision=QUANTITY.revision,
    strategies=QUANTITY.strategies,
    two_line=order_multi.Schedule.WIDTH,
    sources=(
        *ROLLBACK_FIXED.sources,
        "width/Baskets.cs",
        "width/Processes.cs",
        "width/RunPairs.cs",
        "width/ExchangeProbe.cs",
    ),
)
VARIABLE = replace(
    WIDTH,
    folder="width/foreach",
    revision="ea078d04fdbe89db8893278ba47adde390170e3d",
    two_line=order_multi.Schedule.VARIABLE,
    trials=("first",),
    grouped_updates=True,
    ordered_limit=32,
    sources=(
        *(source for source in WIDTH.sources if source != "width/Processes.cs"),
        "width/limit/Conflict.cs",
        "width/foreach/PlaceBasket.cs",
    ),
    overlays=(*WIDTH.overlays, "width/foreach/variable.patch"),
)
PLANNER_BASE = replace(WIDTH, folder="width/before", trials=(*TRIALS, "fourth"))
PLANNER = replace(
    PLANNER_BASE,
    folder="width/after",
    revision="d5690cfb6b07e415eb9827c2c8f4079b54572dda",
    two_line=order_multi.Schedule.WIDTH_ORDERED,
)
BATCH_LIMIT = replace(
    WIDTH,
    folder="width/limit",
    revision="5d1d6f7886df1d9411f4fe9639bbb8e6ecc7d1ba",
    two_line=order_multi.Schedule.BATCH_LIMIT,
    overlays=(*WIDTH.overlays, "width/limit/limit.patch"),
    sources=(
        *WIDTH.sources,
        "width/limit/LimitProcesses.cs",
        "width/limit/Conflict.cs",
    ),
)
MIXED_WIDTH = replace(
    BATCH_LIMIT,
    folder="width/mixed",
    revision="87fd9a05d90590ecf0d9577042b2ba11402ce203",
    two_line=order_multi.Schedule.MIXED_WIDTH,
    ordered_limit=32,
    sources=(*BATCH_LIMIT.sources, "width/mixed/BasketMix.cs"),
    overlays=(*BATCH_LIMIT.overlays, "width/mixed/mix.patch"),
)
ARRIVALS = replace(
    MIXED_WIDTH,
    folder="width/mixed/arrival",
    two_line=order_multi.Schedule.ARRIVALS,
    overlays=(*MIXED_WIDTH.overlays, "width/mixed/arrival/arrival.patch"),
)
SHARED_STOCK = replace(
    ARRIVALS,
    folder="width/mixed/shared",
    two_line=order_multi.Schedule.SHARED_STOCK,
    overlays=(*ARRIVALS.overlays, "width/mixed/shared/shared.patch"),
)
READ_WRITE = replace(
    SHARED_STOCK,
    folder="width/mixed/traffic",
    revision="3ced3a2d315b1a983ea982c93a2184d130a8cbee",
    two_line=order_multi.Schedule.READ_WRITE,
    overlays=(*SHARED_STOCK.overlays, "width/mixed/traffic/traffic.patch"),
)
SATURATION = replace(
    READ_WRITE,
    folder="width/mixed/traffic/saturation",
    two_line=order_multi.Schedule.SATURATION,
    overlays=(*READ_WRITE.overlays, "width/mixed/traffic/saturation/saturation.patch"),
)
SATURATION_REPEAT = replace(
    SATURATION,
    folder="width/mixed/traffic/saturation/repeat",
    repeat_of="saturation",
)
SATURATION_FINE = replace(
    SATURATION,
    folder="width/mixed/traffic/saturation/fine",
    two_line=order_multi.Schedule.SATURATION_FINE,
    overlays=(*SATURATION.overlays, "width/mixed/traffic/saturation/fine/rates.patch"),
)
ISOLATED = replace(
    SATURATION,
    folder="width/mixed/traffic/saturation/isolated",
    two_line=order_multi.Schedule.ISOLATED,
    overlays=(
        *SATURATION.overlays,
        "width/mixed/traffic/saturation/isolated/isolated.patch",
    ),
)
NARROW = replace(
    ISOLATED,
    folder=f"{ISOLATED.folder}/narrow",
    two_line=order_multi.Schedule.NARROW,
    overlays=(*ISOLATED.overlays, f"{ISOLATED.folder}/narrow/narrow.patch"),
)
UPPER = replace(
    ISOLATED,
    folder=f"{ISOLATED.folder}/upper",
    two_line=order_multi.Schedule.UPPER,
    overlays=(*ISOLATED.overlays, f"{ISOLATED.folder}/upper/upper.patch"),
)
PRESSURE = replace(
    UPPER,
    folder=f"{UPPER.folder}/profile",
    two_line=order_multi.Schedule.PRESSURE,
    overlays=(*UPPER.overlays, f"{UPPER.folder}/profile/pool.patch"),
    sources=(*UPPER.sources, f"{UPPER.folder}/profile/PoolClock.cs"),
)
REJECTIONS = replace(
    PRESSURE,
    order_commands=True,
    revision="dfecde1c4dd29072edea30c1937216e17581c498",
    folder=f"{PRESSURE.folder}/rejections/before",
    overlays=(*PRESSURE.overlays, f"{PRESSURE.folder}/rejections/commands.patch"),
    sources=(*PRESSURE.sources, f"{PRESSURE.folder}/rejections/OrderClock.cs"),
)
GROUPED = replace(
    REJECTIONS,
    grouped_updates=True,
    revision="d1b21cf38538e03a02ef7e9fd41ebab41a356621",
    folder=f"{PRESSURE.folder}/rejections/after",
    overlays=(*REJECTIONS.overlays, f"{PRESSURE.folder}/rejections/grouped.patch"),
)
GROUPED_TAIL = replace(
    GROUPED,
    folder=f"{PRESSURE.folder}/rejections/tail",
    trials=(*GROUPED.trials, "fourth", "fifth", "sixth"),
    order_commands=False,
    overlays=(*GROUPED.overlays, f"{PRESSURE.folder}/rejections/tail/tail.patch"),
)
GROUPED_WARM = replace(
    GROUPED_TAIL,
    folder=f"{GROUPED_TAIL.folder}/warm",
    overlays=(*GROUPED_TAIL.overlays, f"{GROUPED_TAIL.folder}/warm/warm.patch"),
)
FOREACH = replace(
    GROUPED_WARM,
    revision="2e97007924039af147a774027a8554372fcf9c99",
    folder="width/foreach/mixed",
    two_line=order_multi.Schedule.FOREACH,
    strategies={"fixed": "Fixed size", "foreach": "Variable size"},
    trials=(*GROUPED_WARM.trials, "seventh", "eighth"),
    sources=(*GROUPED_WARM.sources, "width/foreach/PlaceBasket.cs"),
    overlays=(*GROUPED_WARM.overlays, "width/foreach/mixed/compare.patch"),
)
WRITE_DISPATCH = replace(
    BATCH_LIMIT,
    folder="width/limit/dispatch",
    sources=(*BATCH_LIMIT.sources, "width/limit/WriteDispatch.cs"),
    overlays=(*BATCH_LIMIT.overlays, "width/limit/dispatch.patch"),
    strategies={"together": "single dispatch", "split": "after 16 inserts"},
)
LIMIT_ORDERED_BASE = replace(
    BATCH_LIMIT, folder="width/limit/before", trials=PLANNER_BASE.trials
)
LIMIT_ORDERED = replace(
    LIMIT_ORDERED_BASE,
    folder="width/limit/after",
    revision="1494401894fd2c1446779eeaa10789a4634f5a38",
    ordered_limit=32,
)

LIMIT_CONTROL = replace(
    LIMIT_ORDERED,
    folder="width/limit/control",
    strategies={"sdk": "Up to 32", "split": "Up to 16"},
    overlays=(*LIMIT_ORDERED.overlays, "width/limit/paired-control.patch"),
    sdk_patches=("width/limit/limit-control.patch",),
    trials=TRIALS,
)


@dataclass(frozen=True)
class PlannerComparison:
    """Pair two adapter builds on a common width schedule and pin the report location."""

    before: Study
    after: Study
    report: str


WIDTH_PAIR = PlannerComparison(PLANNER_BASE, PLANNER, "width/planner.json")
LIMIT_PAIR = PlannerComparison(
    LIMIT_ORDERED_BASE, LIMIT_ORDERED, "width/limit/comparison.json"
)
PLANNER_PAIRS = {"width-planner": WIDTH_PAIR, "ordered-limit": LIMIT_PAIR}


QUANTITY_REVERSE = replace(
    QUANTITY,
    folder="quantity/reverse",
    two_line=order_multi.Schedule.QUANTITY_REVERSED,
    overlays=(*QUANTITY.overlays, "quantity/reverse.patch"),
)
TEMPO = replace(
    FAIRNESS,
    folder="flow/tempo",
    two_line=order_multi.Schedule.TEMPO,
    trials=TRIALS[:1],
    overlays=(*FAIRNESS.overlays, "flow/tempo.patch"),
)
FLOW_REVERSE = replace(
    FLOW,
    folder="flow/reverse",
    two_line=order_multi.Schedule.TRAFFIC_REVERSED,
    overlays=(*FLOW.overlays, "flow/reverse.patch"),
)
ROTATED_RACES = replace(
    STOCK_RACES,
    folder="races-rotated",
    overlays=(*STOCK_RACES.overlays, "races/launch.patch"),
    mixed=order_races.Launch.ROTATED,
)
TRACE_REPEAT = replace(
    TRACE_VIEW, folder="traversal-repeat", repeat_of=TRACE_VIEW.folder
)
VARIABILITY = replace(
    TRACE_VIEW,
    folder="variability",
    overlays=(
        *TRACE_VIEW.overlays,
        "single-tail/clock.patch",
        "variability/paired.patch",
    ),
    tail=TailProfile.VARIABILITY,
    trials=SINGLE_TAIL.trials,
    strategies={
        "sdk": "View",
        "evidence": TRACE_VIEW.strategies["evidence"],
        "previous": "Array",
        "repeat": "View",
    },
)
TRACE_STAGES = replace(
    PREPARED_EVIDENCE,
    folder="traversal/base",
    overlays=(*PREPARED_EVIDENCE.overlays, "traversal/profile.patch"),
    reader=EvidenceProfile.TRACE_STAGES,
)
TRACE_PAIR = replace(
    TRACE_STAGES,
    folder="traversal/compare",
    revision=TRACE_VIEW.revision,
    overlays=(*TRACE_STAGES.overlays, "traversal/pair.patch", "traversal/view.patch"),
    reader=EvidenceProfile.TRACE_PAIR,
)
DECODE_BASE = replace(
    EF_EVIDENCE,
    folder="decode/base",
    revision="058fb481fd6a0c51c6faebb02aca09ff2237b648",
    overlays=(*EF_EVIDENCE.overlays, "decode/stages.patch"),
    reader=EvidenceProfile.JSON,
)
DECODE_PAIR = replace(
    DECODE_BASE,
    folder="decode/compare",
    revision=PREPARED_EVIDENCE.revision,
    overlays=(*DECODE_BASE.overlays, "decode/compare.patch"),
    reader=EvidenceProfile.PREPARED,
)
PAIR = Study(
    "result/pair",
    PRIMARY.revision,
    "scalar",
    {"sdk": "Tag", "scalar": "Scalar", "ef": "EF Core", "csharp": "Npgsql"},
    {"sdk": 3, "scalar": 3, "ef": 3, "csharp": 6},
    (*PRIMARY.overlays, "result/tag.patch"),
    sdk_patches=("result/tag-sdk.patch",),
)


def profile(study, name):
    """Instrument either pinned study in a separate binary with the same controls."""
    return replace(
        study,
        folder=name,
        timed_commands=True,
        overlays=("locked/profile.patch", *study.overlays),
    )


STUDIES = {
    "batching": CREATIONS,
    "locked": LOCKED,
    "before": profile(CREATIONS, "locked/before"),
    "after": profile(LOCKED, "locked/after"),
    "primary": PRIMARY,
    "commands": profile(PRIMARY, "primary"),
    "activation": ACTIVATION,
    TRANSITION_TRACE.folder: TRANSITION_TRACE,
    FIRST_PREFIX.folder: FIRST_PREFIX,
    PROCESS_PREFIX.folder: PROCESS_PREFIX,
    DOMAIN.folder: DOMAIN,
    EF_EVIDENCE.folder: EF_EVIDENCE,
    SINGLE_TAIL.folder: SINGLE_TAIL,
    EF_REPEAT.folder: EF_REPEAT,
    PREPARED_EVIDENCE.folder: PREPARED_EVIDENCE,
    TRACE_VIEW.folder: TRACE_VIEW,
    VARIABILITY.folder: VARIABILITY,
    TRACE_REPEAT.folder: TRACE_REPEAT,
    MIXED.folder: MIXED,
    MIXED_ROTATED.folder: MIXED_ROTATED,
    MIXED_END.folder: MIXED_END,
    "rollback-fixed": ROLLBACK_FIXED,
    "rollback-rotated": ROLLBACK_ROTATED,
    "rollback-ends": ROLLBACK_END,
    "rollback-success": ROLLBACK_SUCCESS,
    STOCK_RACES.folder: STOCK_RACES,
    MULTI.folder: MULTI,
    "multi-writes": MULTI_WRITES,
    "multi-before": MULTI_BEFORE,
    "multi-after": MULTI_AFTER,
    "flow": FLOW,
    "fairness": FAIRNESS,
    "quantity": QUANTITY,
    "width": WIDTH,
    **{name: pair.after for name, pair in PLANNER_PAIRS.items()},
    "write-dispatch": WRITE_DISPATCH,
    "limit-control": LIMIT_CONTROL,
    "batch-limit": BATCH_LIMIT,
    "variable-baskets": VARIABLE,
    "mixed-width": MIXED_WIDTH,
    "arrivals": ARRIVALS,
    "shared-stock": SHARED_STOCK,
    "read-write": READ_WRITE,
    "saturation": SATURATION,
    "saturation-repeat": SATURATION_REPEAT,
    "saturation-fine": SATURATION_FINE,
    "saturation-isolated": ISOLATED,
    "saturation-narrow": NARROW,
    "saturation-upper": UPPER,
    "pool-pressure": PRESSURE,
    "rejections-before": REJECTIONS,
    "rejections-after": GROUPED,
    "grouped-tail": GROUPED_TAIL,
    "grouped-warm": GROUPED_WARM,
    "foreach-mixed": FOREACH,
    "quantity-reverse": QUANTITY_REVERSE,
    "fairness-tempo": TEMPO,
    "flow-reverse": FLOW_REVERSE,
    "stock-counters": STOCK_COUNTERS,
    "stock-prototype": STOCK_PROTOTYPE,
    "stock-ordered": ORDERED,
    "stock-ordered-reverse": ORDERED_REVERSE,
    "stock-ordered-counters": ORDERED_COUNTERS,
    "stock-repeat": ORDERED_REPEAT,
    "stock-repeat-reverse": ORDERED_REPEAT_REVERSE,
    "spec-initial": SPEC_INITIAL,
    "spec-profile": SPEC_PROFILE,
    "spec-matched": SPEC,
    "spec-matched-reverse": SPEC_REVERSED,
    "spec-repeat": SPEC_REPEAT,
    "spec-repeat-reverse": SPEC_REPEAT_REVERSED,
    "spec-native": SPEC_NATIVE,
    "spec-native-reverse": SPEC_NATIVE_REVERSED,
    "scarcity": SCARCITY,
    "scarcity-reverse": SCARCITY_REVERSED,
    "tail-delete": TAIL_DELETE,
    "tail-length-reverse": TAIL_LENGTH_REVERSED,
    "tail-length": TAIL_LENGTH,
    "tail-plans": TAIL_PLANS,
    "tail-forward": TAIL_MATCHED,
    "tail-reverse": TAIL_REVERSED,
    "tail-repeat-forward": TAIL_REPEAT,
    "tail-repeat-reverse": TAIL_REPEAT_REVERSED,
    "tail-clocks": TAIL_CLOCKS,
    "tail-candidate": TAIL_CANDIDATE,
    "tail-candidate-reverse": TAIL_CANDIDATE_REVERSED,
    "popular-repeat-forward": POPULAR_REPEAT,
    "popular-repeat-reverse": POPULAR_REPEAT_REVERSED,
    "popular-plain-forward": POPULAR_NATIVE,
    "popular-plain-reverse": POPULAR_NATIVE_REVERSED,
    "popular-initial": POPULAR_INITIAL,
    "popular-profile": POPULAR_PROFILE,
    "popular-forward": POPULAR,
    "popular-reverse": POPULAR_REVERSED,
    "overlap-forward": OVERLAP,
    "overlap-reverse": OVERLAP_REVERSED,
    "finish-initial": FINISH_INITIAL,
    "finish-profile": FINISH_PROFILE,
    "finish-matched": LEAF,
    "finish-reverse": LEAF_REVERSED,
    "lock-initial": LOCK_PROFILE,
    "lock-matched": SELECTIVE,
    "lock-reverse": SELECTIVE_REVERSED,
    "lock-profile": SELECTIVE_PROFILE,
    "multi-pipeline": PIPELINED,
    "multi-pipeline-reverse": PIPELINE_REVERSED,
    "multi-pipeline-profile": PIPELINE_PROFILE,
    ROTATED_RACES.folder: ROTATED_RACES,
    "trace-stages": TRACE_STAGES,
    "trace-pair": TRACE_PAIR,
    "decode-base": DECODE_BASE,
    "decode-compare": DECODE_PAIR,
    "result": RESULT,
    "result-commands": profile(RESULT, "result"),
    "result-pair": PAIR,
}


def patches(probe, study=CREATIONS):
    """Extend the pinned admission and handoff driver without changing earlier trials."""
    return (
        *gate.patches(probe, gate.RUNS[0]),
        probe / "batching/driver.patch",
        *(probe / name for name in study.overlays),
    )


def inputs_for(probe, study):
    """Include any experimental SDK overlays in the archived source hashes."""
    extra = (*study.sdk_patches, *study.sources)
    return (*patches(probe, study), *(probe / name for name in extra))


def phases(row, expected):
    """Partition elapsed time per completed order without adding overlapping queue waits."""
    intervals = row["intervals"]
    if len(intervals) != matrix.COUNT:
        raise ValueError("Incomplete transaction profile")
    locks = writes = total = 0
    for item in intervals:
        commands = item["Commands"]
        transaction = item["Transaction"]
        if (
            len(commands) != expected
            or any(type(t) is not int or t <= 0 for t in commands)
            or type(transaction) is not int
            or sum(commands) > transaction
        ):
            raise ValueError("Invalid provider intervals")
        # The pinned stores always lock stock then order, followed by write commands.
        locks += sum(commands[:2])
        writes += sum(commands[2:])
        total += transaction
    elapsed = row["elapsed"]
    if total > elapsed:
        raise ValueError("Overlapping shared-key transactions")
    values = (locks, writes, total - locks - writes, elapsed - total, total, elapsed)
    return {
        metric: ns / (1000 * matrix.COUNT)
        for metric, ns in zip(PHASES, values, strict=True)
    }


def expected_examples():
    """Build the reference histories from fixed requests, seed stock and known outcomes."""
    # The first SKU starts with one unit, then an independent fixture starts with three.
    # A prior order belongs to sku0 even when the conflicting request names sku1.
    paths = {
        "missing-before-debit": ("o0", "absent", 0, 0, None),
        "negative-before-stale": ("o0", "sku0", -1, 7, 1),
        "insufficient-before-stale": ("o0", "sku0", 2, 7, 1),
        "revision-mismatch": ("o0", "sku0", 1, -1, 1),
        "exact-stock": ("o0", "sku0", 1, 0, 1),
        "replay-before-debit": ("o0", "sku0", 1, 0, 0),
        "conflict-before-debit": ("o0", "sku0", 0, 0, 0),
        "empty-before-stale": ("o1", "sku0", 1, 0, 0),
        "initial-order": ("o0", "sku0", 1, 0, 3),
        "other-sku": ("o0", "sku1", 1, 0, 3),
        "missing-before-replay": ("o0", "absent", 1, 0, None),
        "hold-collision": ("o0", "sku0", 1, 0, 3),
        "event-collision": ("o0", "sku0", 1, 0, 3),
    }
    submitted = {
        "Id": "o0",
        "Tenant": "local",
        "Sku": "sku0",
        "Quantity": 1,
        "Status": "Submitted",
    }
    histories = {}
    for name, (key, sku, quantity, expected, available) in paths.items():
        outcome = EF_EVIDENCE.rule_checks["sdk"][name]
        request = {"Id": key, "Sku": sku, "Quantity": quantity, "Expected": expected}
        before = None
        if available is not None:
            before = {
                "Id": sku,
                "Tenant": "local",
                "Available": available,
                "Revision": int(available == 0),
            }
        after = before
        prior = None
        debit = None
        failed = {"hold-collision": "Hold", "event-collision": "Enqueue"}.get(name)
        created = {"Submit": None, "Hold": None, "Enqueue": None}
        if before is None:
            steps = ["Stock", "Yes"]
        elif name in ("replay-before-debit", "conflict-before-debit", "other-sku"):
            prior = submitted
            steps = [
                "Stock",
                "No",
                "Order",
                "Yes",
                "Yes" if outcome == "Replay" else "No",
            ]
        else:
            debit = "Placed" if failed else outcome
            steps = ["Stock", "No", "Order", "No", "Debit"]
            if debit == "Rejected":
                steps.append("Yes")
            elif debit == "Stale":
                steps.extend(("No", "Yes"))
            else:
                steps.extend(("No", "No"))
                for operation in created:
                    steps.append(operation)
                    if operation == failed:
                        break
                    created[operation] = True
                if not failed:
                    after = {**before, "Available": available - quantity, "Revision": 1}

        # A failed operation ends the attempt without advancing to another node.
        events = [event for step in steps for event in ("Enter", step, "Advance")]
        if failed:
            events.pop()
        else:
            events.append("Enter")
        events.append("Terminal")
        execution = dict(
            Id=key,
            Attempt=f"attempt-{expected}",
            Before=before,
            Prior=prior,
            Debit=debit,
            **created,
            Failure="WriteConflict" if failed else None,
            Outcome=outcome,
            Events=events,
        )
        histories[name] = {"Input": request, "Execution": execution, "After": after}
    return histories


def check_rules(data, study):
    """Check the untimed rule fixture and normalized records for both native drivers."""
    if study.rule_checks is not None and data.get("rules") != study.rule_checks:
        raise ValueError("Unexpected placement rule outcomes")

    if study.evidence_arms:
        examples = expected_examples()
        histories = {arm: examples for arm in study.evidence_arms}
        # JSON comparison also distinguishes boolean operation results from counts.
        if json.dumps(data.get("examples"), sort_keys=True) != json.dumps(
            histories, sort_keys=True
        ):
            raise ValueError("Incorrect execution evidence or rollback state")


def checked(data, index, expanded, study=CREATIONS):
    """Yield matched measurements after checking schedule, handoffs and command counts."""
    if study.two_line and study.two_line.width:
        yield from order_width.checked(data, index, study)
        return
    if study.two_line:
        yield from order_multi.checked(data, index, study.strategies, study.two_line)
        return
    long_run = study.tail == TailProfile.VARIABILITY
    count = matrix.COUNT * (4 if long_run else 1)
    if (
        data["trial"] != index
        or data["strategies"] != study.strategies
        or data["count"] != count
        or data["rounds"] != matrix.ROUNDS
        or data["warmups"] != 2
        or data["frequency"] != 1_000_000_000
        or data["fullTrace"] is not expanded
        or tuple(data["checks"]) != placement.CHECKS
        or len(data["samples"])
        != matrix.ROUNDS * len(study.scenarios) * len(study.strategies)
    ):
        raise ValueError("Unexpected placement setup or incomplete trials")
    if {arm: len(sql) for arm, sql in data["commands"].items()} != study.commands:
        raise ValueError("Unexpected PostgreSQL dispatch count")

    check_rules(data, study)
    peer = study.reference_peer or study.control
    if (
        study.rule_checks is not None
        and data["commands"][peer] != data["commands"][study.reference]
    ):
        if peer == "sdk":
            raise ValueError("Changed SDK SQL between completion policies")
        raise ValueError("Changed EF domain SQL")

    # The four cyclic permutations of 0,1,3,2 balance position and predecessor.
    labels = ("sdk", study.control, study.reference, "csharp")
    if long_run:
        # Both view arms and the array arm share the SDK store. Preflight
        # commands and rule histories still name the original stores.
        labels = ("sdk", "evidence", "previous", "repeat")
    timed_evidence = set(study.evidence_arms)
    if study.mixed == order_mixed.Schedule.TRANSACTION_END:
        # Only timed batches replace the plain EF arm with a second journal.
        timed_evidence.add(study.reference)
    racing = isinstance(study.mixed, order_races.Launch)
    examples = expected_examples() if study.mixed else None
    rows = iter(data["samples"])
    for number in range(matrix.ROUNDS):
        if study.mixed and not racing:
            reference = order_mixed.expected(examples, study.mixed, number)
        for step in range(len(study.scenarios)):
            scenario = (step + index + number) % len(study.scenarios)
            name, clients, skus = study.scenarios[scenario]
            batch = {}
            if study.tail == TailProfile.CROSSOVER:
                # Within each round split ABBA or BAAB into adjacent AB and BA pairs.
                first = study.evidence_arms
                if (number + index) % 2:
                    first = first[::-1]
                order = first + first[::-1]
            else:
                order = tuple(
                    labels[(number + index + offset) % len(labels)]
                    for offset in (0, 1, 3, 2)
                )
            for arm in order:
                row = next(rows)
                if (
                    row["round"] != number
                    or row["arm"] != arm
                    or row["name"] != name
                    or row["clients"] != clients
                    or row["skus"] != skus
                    or (not study.mixed and row["handoff"] is not True)
                    or type(row["cpuNs"]) is not int
                    or row["cpuNs"] <= 0
                ):
                    raise ValueError("Invalid placement order, contention or CPU clock")
                if study.evidence_arms and not study.mixed:
                    expected = count if long_run or arm in study.evidence_arms else 0
                    if (
                        type(row.get("verified")) is not int
                        or row["verified"] != expected
                    ):
                        raise ValueError("Incomplete execution evidence")
                costs = placement.batch_metrics(
                    row, clients, skus, data["frequency"], count=count
                )
                if racing:
                    costs.update(
                        order_races.check(
                            row, examples, study.mixed, evidence=arm in timed_evidence
                        )
                    )
                elif study.mixed:
                    costs.update(
                        order_mixed.check(
                            row, reference, evidence=arm in timed_evidence
                        )
                    )
                else:
                    costs["hints"], _ = gate.handoffs(row, 1, orders=count)
                costs["cpuUs"] = row["cpuNs"] / (1000 * count)
                if study.timed_commands:
                    costs.update(phases(row, study.commands[arm]))
                elif "intervals" in row:
                    raise ValueError("Instrumented data in a throughput schedule")
                if study.tail:
                    costs.update(stage_costs(row, expanded))
                    if long_run:
                        costs.update(window_costs(row, costs["tailIndex"]))
                batch[arm] = costs
                if study.tail == TailProfile.CROSSOVER and len(batch) == 2:
                    yield name, batch
                    batch = {}
            if batch:
                yield name, batch


def effect(rows, control, metrics=METRICS, *, candidate_arm="sdk"):
    """Compare the batched SDK with one control within rounds and within each trial."""
    result = {}
    rates = ("ordersPerSecond", "attemptsPerSecond", "unitsPerSecond", "linesPerSecond")
    for metric in metrics:
        candidate = [row[candidate_arm][metric] for row in rows]
        baseline = [row[control][metric] for row in rows]
        if metric not in (
            *METRICS,
            *rates,
            *order_read_write.READ_METRICS,
            "p99ScheduledUs",
            "placedP50Us",
            "rejectedP50Us",
        ):
            differences = [x - y for x, y in zip(candidate, baseline, strict=True)]
            result[metric] = {
                "deltaUs": median(differences),
                "trialDeltasUs": [
                    median(differences[i : i + matrix.ROUNDS])
                    for i in range(0, len(rows), matrix.ROUNDS)
                ],
                "wins": sum(x < 0 for x in differences),
                "pairs": len(differences),
            }
            continue
        paired = compare(candidate, baseline)
        wins = paired["faster"]
        if metric in rates:
            wins = compare(baseline, candidate)["faster"]
        result[metric] = {
            "ratio": paired["pairedRatio"],
            "wins": wins,
            "pairs": paired["pairs"],
            "trialRatios": [
                compare(
                    candidate[start : start + matrix.ROUNDS],
                    baseline[start : start + matrix.ROUNDS],
                )["pairedRatio"]
                for start in range(0, len(rows), matrix.ROUNDS)
            ],
        }
    return result


def stage_costs(row, expanded):
    """Check disjoint request clocks and locate each batch's latency-ranked request."""
    clocks = ("stockNs", "commitNs", "checkNs", "readbackNs")
    for key in (*clocks, "collections"):
        values = row.get(key, [])
        if len(values) != len(row["ticks"]) or any(
            type(t) is not int or t < 0 for t in values
        ):
            raise ValueError("Incomplete single-client clocks")
    for i, elapsed in enumerate(row["ticks"]):
        times = [row[key][i] for key in clocks]
        if (
            sum(times) > elapsed
            or min(row["stockNs"][i], row["commitNs"][i], row["readbackNs"][i]) == 0
            or (row["checkNs"][i] > 0) != expanded
        ):
            raise ValueError("Overlapping or missing single-client stages")
    ticks = row["ticks"]
    index = ticks.index(percentile(ticks))
    return {
        "tailIndex": index,
        "tailCollection": row["collections"][index] > 0,
        "firstUs": ticks[0] / 1000,
        "afterFirstUs": percentile(ticks[1:]) / 1000,
        "afterEightUs": percentile(ticks[8:]) / 1000,
        **{key: row[key][index] for key in clocks},
        **{f"{key}P99": percentile(row[key]) for key in clocks},
    }


def window_costs(row, index):
    """Compare equal-sized windows and locate post-reset and GC overlap at p99."""
    ticks = row["ticks"]
    width = matrix.COUNT
    return {
        "firstWindowUs": percentile(ticks[:width]) / 1000,
        "laterWindowsUs": median(
            percentile(ticks[i : i + width]) for i in range(width, len(ticks), width)
        )
        / 1000,
        "remainingUs": percentile(ticks[width:]) / 1000,
        "withoutCheckUs": percentile(
            [t - c for t, c in zip(ticks, row["checkNs"], strict=True)]
        )
        / 1000,
        "checkShare": row["checkNs"][index] / ticks[index],
        "commitShare": row["commitNs"][index] / ticks[index],
        # Attribute each batch's p99 request against that batch's typical
        # request. Independent stage p99s can come from different orders.
        "tailExcessUs": (ticks[index] - median(ticks)) / 1000,
        **{
            key.removesuffix("Ns") + "ExcessUs": (row[key][index] - median(row[key]))
            / 1000
            for key in ("stockNs", "commitNs", "checkNs", "readbackNs")
        },
    }


def variability_report(trials, expanded, study):
    """Keep independent process ratios and distinguish p99 of pooled orders from paired p99."""
    rows = []
    pooled = {arm: [] for arm in study.strategies}
    for index, trial in enumerate(study.trials):
        data = trials[trial]
        rows.extend(pair for _, pair in checked(data, index, expanded, study))
        for arm, tails in pooled.items():
            ticks = [
                t for row in data["samples"] if row["arm"] == arm for t in row["ticks"]
            ]
            tails.append(percentile(ticks))
    metrics = (
        "p99Us",
        "p50Us",
        "firstWindowUs",
        "laterWindowsUs",
        "remainingUs",
        "afterEightUs",
        "withoutCheckUs",
        "stockNsP99",
        "commitNsP99",
        "checkNsP99",
        "readbackNsP99",
        "bytes",
    )
    return {
        "orders": sum(
            len(row["ticks"]) for data in trials.values() for row in data["samples"]
        ),
        "sdkOver": {
            arm: {
                **profile_effects(rows, "sdk", arm, metrics),
                "medianAbsolutePairedChange": {
                    key: median(
                        abs(row["sdk"][key] / row[arm][key] - 1) for row in rows
                    )
                    for key in ("firstWindowUs", "p99Us")
                },
                "pooledP99Ratios": [
                    a / b for a, b in zip(pooled["sdk"], pooled[arm], strict=True)
                ],
            }
            for arm in pooled
            if arm != "sdk"
        },
        "arms": {
            arm: {
                "medians": {
                    key: median(row[arm][key] for row in rows)
                    for key in (
                        *metrics,
                        "checkShare",
                        "commitShare",
                        "tailExcessUs",
                        "stockExcessUs",
                        "commitExcessUs",
                        "checkExcessUs",
                        "readbackExcessUs",
                    )
                },
                "tailInFirstEight": sum(row[arm]["tailIndex"] < 8 for row in rows),
                "tailCollection": sum(row[arm]["tailCollection"] for row in rows),
            }
            for arm in pooled
        },
    }


def tail_report(trials, expanded, study):
    """Compare adjacent SDK and EF runs, repeated stores and pooled trial tails."""
    arms = study.evidence_arms
    batches = {arm: [] for arm in arms}
    trial_ratios = []
    for index, trial in enumerate(study.trials):
        data = trials[trial]
        pooled = {arm: [] for arm in arms}
        for _, pair in checked(data, index, expanded, study):
            for arm in arms:
                batches[arm].append(pair[arm])
        for sample in data["samples"]:
            pooled[sample["arm"]].extend(sample["ticks"])
        sdk, ef = (percentile(pooled[arm]) for arm in arms)
        trial_ratios.append(sdk / ef)

    def ratios(left, right):
        """Keep the trial as the unit of replication, including same-store controls."""
        width = len(left) // len(trials)
        return {
            **compare(left, right),
            "trialRatios": [
                compare(left[i : i + width], right[i : i + width])["pairedRatio"]
                for i in range(0, len(left), width)
            ],
        }

    controls = {}
    for arm, rows in batches.items():
        tails = [row["p99Us"] for row in rows]
        controls[arm] = {
            "firstOverSecond": ratios(tails[::2], tails[1::2]),
            "firstEight": sum(row["tailIndex"] < 8 for row in rows),
            "withCollection": sum(row["tailCollection"] for row in rows),
            "medians": {
                key: median(row[key] for row in rows)
                for key in (
                    "p99Us",
                    "firstUs",
                    "stockNs",
                    "commitNs",
                    "checkNs",
                    "readbackNs",
                )
            },
        }
    metrics = [
        "p50Us",
        "p99Us",
        "firstUs",
        "afterFirstUs",
        "afterEightUs",
        "stockNsP99",
        "commitNsP99",
        "readbackNsP99",
    ]
    if expanded:
        metrics.append("checkNsP99")
    return {
        "orders": sum(map(len, batches.values())) * matrix.COUNT,
        "arms": controls,
        "pooledTrialRatios": trial_ratios,
        "sdkOverEvidence": {
            key: ratios(*([row[key] for row in batches[arm]] for arm in arms))
            for key in metrics
        },
    }


def verify_repeat(probe, inputs, trials, expanded, base, *, retain_samples=True):
    """Require new samples from the original binary, runtime and source inputs."""
    schedule = (
        "validated" if base.two_line else ("expanded" if expanded else "ordinary")
    )
    baseline = probe / base.folder / schedule
    previous = read_json(baseline / "inputs.json")
    if any(
        previous[key] != inputs[key]
        for key in ("sources", "binaries", "sdk", "linux", "postgres")
    ):
        raise ValueError("Changed repeat build")
    if set(previous["trials"].values()).intersection(inputs["trials"].values()):
        raise ValueError("Reused original trial")
    original = {}
    settings = (
        "postgresImage",
        "runtimes",
        "strategies" if base.two_line else "commands",
    )
    for name, data in matrix.iter_verified_trials(
        baseline, probe / "matrix", inputs_for(probe, base), base.trials
    ):
        if any(data[key] != trials[name][key] for key in settings):
            raise ValueError("Changed repeat SQL or runtime")
        if retain_samples:
            original[name] = data
        del data

    return original


def repeat_tails(probe, inputs, trials, expanded, base=EF_EVIDENCE):
    """Report sensitivity to batch boundaries without trimming scores."""
    original = verify_repeat(probe, inputs, trials, expanded, base)

    def sensitivity(*runs):
        """Compute the same paired statistic after skipping the first one or eight requests."""
        sdk, ef = (
            [
                row["ticks"]
                for samples in runs
                for data in samples.values()
                for row in data["samples"]
                if row["arm"] == arm and row["name"] == "single"
            ]
            for arm in base.evidence_arms
        )
        results = {
            f"skip{skip}": compare(
                [percentile(ticks[skip:]) for ticks in sdk],
                [percentile(ticks[skip:]) for ticks in ef],
            )
            for skip in (0, 1, 8)
        }

        # Preserve the published historical repeat. On the trace-view
        # comparison also weight all requests within each process equally.
        if base == TRACE_VIEW and len(runs) == 2:
            results["tailInFirstEight"] = {
                arm: sum(ticks.index(percentile(ticks)) < 8 for ticks in batches)
                for arm, batches in zip(base.evidence_arms, (sdk, ef), strict=True)
            }
            for skip in (0, 8):
                results[f"skip{skip}"]["pooledTrialRatios"] = [
                    percentile(
                        [
                            t
                            for batch in sdk[i : i + matrix.ROUNDS]
                            for t in batch[skip:]
                        ]
                    )
                    / percentile(
                        [t for batch in ef[i : i + matrix.ROUNDS] for t in batch[skip:]]
                    )
                    for i in range(0, len(sdk), matrix.ROUNDS)
                ]
        return results

    return {
        "original": sensitivity(original),
        "repeat": sensitivity(trials),
        "combined": sensitivity(original, trials),
    }


DECODE_COUNT = matrix.COUNT * 16
DECODE_CALLS = {
    "Total": 1,
    "Lookup": DECODE_COUNT * 6,
    "Relation": DECODE_COUNT * 2,
    "Stock": DECODE_COUNT,
    "Order": DECODE_COUNT,
    "Scalar": DECODE_COUNT * 3,
    "Terminal": DECODE_COUNT,
}


def check_clock(clock, calls):
    """Reject incomplete, negative or malformed synchronous cost counters."""
    if (
        type(clock.get("Calls")) is not int
        or clock["Calls"] != calls
        or type(clock.get("Ticks")) is not int
        or clock["Ticks"] <= 0
        or type(clock.get("Bytes")) is not int
        or clock["Bytes"] < 0
    ):
        raise ValueError("Invalid decoder clock or operation count")


def decode_costs(plain, blocks):
    """Require complete disjoint clocks and normalize one round by full record decodes."""
    if set(blocks) != set(DECODE_CALLS):
        raise ValueError("Incomplete decoder stages")
    for key, clock in {"Plain": plain, **blocks}.items():
        check_clock(clock, DECODE_CALLS.get(key, 1))
    costs = {}
    for source, unit in (("Ticks", "Ns"), ("Bytes", "Bytes")):
        remaining = blocks["Total"][source]
        for key, clock in blocks.items():
            if key != "Total":
                remaining -= clock[source]
                costs[key + unit] = clock[source] / DECODE_COUNT
        if remaining < 0:
            raise ValueError("Overlapping decoder stages")
        # The residual includes trace validation, record assembly and probe overhead.
        costs["remaining" + unit] = remaining / DECODE_COUNT
        costs["plain" + unit] = plain[source] / DECODE_COUNT
    return costs


def profile_samples(trials, study, field):
    """Require fixed trial order, workload, timing resolution and independent evidence checks."""
    for index, name in enumerate(study.trials):
        data = trials[name]
        if (
            data["trial"] != index
            or data["frequency"] != 1_000_000_000
            or data["count"] != matrix.COUNT
            or data["rounds"] != matrix.ROUNDS
            or len(data[field]) != matrix.ROUNDS
            or (field == "samples" and data.get("warmups") != 2)
        ):
            raise ValueError("Unexpected evidence profile setup")
        check_rules(data, study)
        for number, sample in enumerate(data[field]):
            if sample["round"] != number:
                raise ValueError("Reordered decoder round")
            yield sample


def profile_effects(rows, candidate, control, metrics):
    """Compare round totals and keep independent process ratios."""
    effects = {}
    for key in metrics:
        values = [row[candidate][key] for row in rows]
        controls = [row[control][key] for row in rows]
        effects[key] = {
            **compare(values, controls),
            "trialRatios": [
                compare(values[i : i + matrix.ROUNDS], controls[i : i + matrix.ROUNDS])[
                    "pairedRatio"
                ]
                for i in range(0, len(rows), matrix.ROUNDS)
            ],
        }
    return effects


def traversal_report(trials, study):
    """Separate diagnostic scans from the balanced first-access comparison on fresh orders."""
    paired = study.reader == EvidenceProfile.TRACE_PAIR
    clocks = (
        ("direct", "expanded")
        if paired
        else ("expand", "walk", "validate", "decode", "construct", "check")
    )
    expected = {"round", *clocks}
    if paired:
        expected.add("verified")
    calls = matrix.COUNT // 2 if paired else matrix.COUNT
    rows = []
    verified = 0
    for sample in profile_samples(trials, study, "samples"):
        if set(sample) != expected:
            raise ValueError("Incomplete trace profile")
        if paired:
            if (
                type(sample["verified"]) is not int
                or sample["verified"] != 32 * matrix.COUNT
            ):
                raise ValueError("Incomplete event comparison")
            verified += sample["verified"]
        row = {}
        for key in clocks:
            clock = sample[key]
            check_clock(clock, calls)
            row[key] = {"ns": clock["Ticks"] / calls, "bytes": clock["Bytes"] / calls}
        rows.append(row)
    result = {
        "orders": len(rows) * matrix.COUNT,
        "medians": {
            key: {
                unit: median(row[key][unit] for row in rows) for unit in ("ns", "bytes")
            }
            for key in clocks
        },
    }
    if paired:
        result["verifiedEvents"] = verified
        result["directOverExpanded"] = profile_effects(
            rows, "direct", "expanded", ("ns", "bytes")
        )
    return result


def decoder_report(trials, study):
    """Check real retained results, then pair old and prepared readers within each round."""
    rows = []
    paired = study.reader == EvidenceProfile.PREPARED
    readers = ("prepared", "json") if paired else ("json",)
    for sample in profile_samples(trials, study, "profile"):
        if any((key in sample) != paired for key in ("legacy", "legacyBlocks")):
            raise ValueError("Missing or reordered decoder pair")
        row = {readers[0]: decode_costs(sample["plain"], sample["blocks"])}
        if paired:
            row["json"] = decode_costs(sample["legacy"], sample["legacyBlocks"])
        rows.append(row)

    result = {
        "orders": len(trials) * matrix.COUNT,
        "decodesPerReaderPerPass": len(rows) * DECODE_COUNT,
        "medians": {
            reader: {
                metric: median(row[reader][metric] for row in rows)
                for metric in rows[0][reader]
            }
            for reader in readers
        },
    }
    if paired:
        result["preparedOverJson"] = profile_effects(
            rows, "prepared", "json", ("plainNs", "plainBytes")
        )
    return result


def workload_details(batches, study):
    """Summarize handoffs for success-only runs or per-outcome medians for mixed traffic."""
    if study.two_line:
        extra = {}
        if study.two_line.comparator:
            arm = study.two_line.comparator
            extra[f"{arm}OverEf"] = effect(batches, "ef", candidate_arm=arm)
            extra["repeatVictims"] = {
                arm: sum(batch[arm]["repeatVictims"] for batch in batches)
                for arm in study.strategies
            }
        return {
            **extra,
            "deadlocks": {
                arm: sum(batch[arm]["retries"] for batch in batches)
                for arm in study.strategies
            },
        }
    if not study.mixed:
        return {
            "handoffs": {
                arm: sum(row[arm]["hints"] for row in batches)
                for arm in study.strategies
            }
        }
    if isinstance(study.mixed, order_races.Launch):
        return order_races.summary(batches, study.strategies)
    paths = order_mixed.EXAMPLES
    details = {
        "pathP50Us": profile_effects(batches, "sdk", study.control, paths),
        "pathMediansUs": {
            arm: {
                outcome: median(row[arm][outcome] for row in batches)
                for outcome in paths
            }
            for arm in study.strategies
        },
    }
    if study.reference_peer == "sdk":
        details["sdkOverCommit"] = profile_effects(
            batches, "sdk", study.reference, paths
        )
    if study.mixed == order_mixed.Schedule.TRANSACTION_END:
        details["efCommitOverRollback"] = profile_effects(
            batches, study.reference, study.control, paths
        )
        details["sdkOverEfCommit"] = profile_effects(
            batches, "sdk", study.reference, paths
        )
    return details


def finish_summary(batches, strategies):
    """Compare batch means and actual latency-ranked requests across SDK arms."""
    result = {}
    for group in ("meanUs", "p99RequestUs"):
        rows = [{arm: batch[arm][group] for arm in strategies} for batch in batches]
        result[group] = {
            "medians": {
                arm: {
                    k: median(row[arm][k] for row in rows)
                    for k in order_multi.FINISH_FIELDS
                }
                for arm in strategies
            },
            "sdkMinusBatched": effect(rows, "batched", order_multi.FINISH_FIELDS),
        }
    return result


def trial_stream(probe, folder, study):
    """Check the SDK pin and prepare runtime and evidence verification per trial."""
    trials = matrix.iter_verified_trials(
        folder,
        probe / "matrix",
        inputs_for(probe, study),
        study.trials,
        strategy_key="rules" if study.reader else "strategies",
    )
    inputs = read_json(folder / "inputs.json")
    if inputs["sdk"] != study.revision or "environment" in inputs:
        raise ValueError("Unexpected SDK or runtime override")
    return trials, inputs


def verified_inputs(probe, folder, study):
    """Verify the SDK, driver, assemblies and raw files before pairing any workloads."""
    trials, inputs = trial_stream(probe, folder, study)
    return dict(trials), inputs


def saturation_report(probe, folder, study):
    """Discard large read arrays between trials after checking all calls and clocks."""
    trials, inputs = trial_stream(probe, folder, study)
    if study is FOREACH:
        return order_tail.foreach_summary(trials, study)
    if study is GROUPED_TAIL or study is GROUPED_WARM:
        return order_tail.summary(trials, study, sustained=study is GROUPED_WARM)
    if study.two_line == order_multi.Schedule.PRESSURE:
        return order_pool.summary(trials, study)
    groups = rotation_groups(study)
    profiles = {}
    for index, (name, data) in enumerate(trials):
        for case, batch in order_width.checked(data, index, study):
            groups[case].append(batch)
        del data["samples"]
        profiles[name] = data
    if study.repeat_of:
        verify_repeat(
            probe,
            inputs,
            profiles,
            True,
            STUDIES[study.repeat_of],
            retain_samples=False,
        )
    report = order_saturation.summary(groups, study)
    if study.two_line.isolated:
        report["resources"] = {
            name: order_isolation.verified(
                data["resources"], quiet=study.two_line.quiet_host
            )
            for name, data in profiles.items()
        }
    report["profile"] = order_width.profile(profiles, study)
    return report


def summarize(probe, folder, expanded, study=CREATIONS):
    """Summarize only trials that match the published source and assembly digests."""
    if study.two_line and study.two_line.rates:
        return saturation_report(probe, folder, study)
    trials, inputs = verified_inputs(probe, folder, study)
    if study is VARIABLE:
        return order_width.variable_summary(trials, study)
    if study is WRITE_DISPATCH:
        return order_width.dispatch_summary(trials, study)
    if study.two_line and study.two_line.mixed_width:
        return mix_summary(trials, study, width_groups(trials, study))
    if study.two_line and study.two_line.width:
        return width_summary(trials, study, width_groups(trials, study))
    if study.two_line and study.two_line.fairness:
        return order_fairness.summary(trials, study)
    if study.reader in (EvidenceProfile.TRACE_STAGES, EvidenceProfile.TRACE_PAIR):
        return traversal_report(trials, study)
    if study.reader:
        return decoder_report(trials, study)
    if study.tail == TailProfile.VARIABILITY:
        return variability_report(trials, expanded, study)
    if study.tail == TailProfile.CROSSOVER:
        return tail_report(trials, expanded, study)
    if study.two_line and (
        study.two_line.traffic or study.two_line.scarcity or study.two_line.by_length
    ):
        rows = rotation_groups(study)
        for index, name in enumerate(study.trials):
            for case, batch in checked(trials[name], index, True, study):
                rows[case].append(batch)
        if study.repeat_of:
            verify_repeat(probe, inputs, trials, expanded, STUDIES[study.repeat_of])
        if study.two_line.quantity:
            return quantity_summary(rows, study)
        if study.two_line.traffic:
            return traffic_summary(rows, study)
        if study.two_line == order_multi.Schedule.STOCK_PLANS:
            return order_multi.stock_plan_summary(rows, study)
        if study.two_line == order_multi.Schedule.PREVIEW:
            return order_multi.preview_summary(rows, study)
        if study.two_line.scarcity:
            return scarcity_summary(rows, study)
        return length_summary(rows, study.strategies)
    if study.two_line and study.two_line.plans:
        return order_multi.plan_summary(trials, study)
    if study.two_line and study.two_line.profiled:
        report = {
            order_multi.Schedule.OCCUPANCY: order_multi.lock_summary,
            order_multi.Schedule.POPULAR_INITIAL: order_multi.popular_summary,
            order_multi.Schedule.POPULAR: order_multi.popular_summary,
            order_multi.Schedule.FINISH: finish_summary,
        }.get(study.two_line, order_multi.profile_summary)
        statements = (
            read_json(probe / "multi-writes/statements.json")
            if report is order_multi.profile_summary
            else None
        )
        batches = [
            batch
            for index, name in enumerate(study.trials)
            for _, batch in order_multi.checked(
                trials[name], index, study.strategies, study.two_line, statements
            )
        ]
        return {
            "orders": len(batches) * matrix.COUNT * len(study.strategies),
            **report(batches, study.strategies),
        }
    metrics = PHASES if study.timed_commands else METRICS
    rows = {case: [] for case, _, _ in study.scenarios}
    for index, trial in enumerate(study.trials):
        for case, batch in checked(trials[trial], index, expanded, study):
            rows[case].append(batch)
    result = {
        "orders": sum(map(len, rows.values())) * len(study.strategies) * matrix.COUNT,
        "commands": study.commands,
        "cases": {
            case: {
                "medians": arm_medians(batches, study.strategies, metrics),
                **workload_details(batches, study),
                **(
                    {
                        f"{study.control}Over{study.reference.capitalize()}": effect(
                            batches,
                            study.reference,
                            metrics,
                            candidate_arm=study.control,
                        )
                    }
                    if study.control != "serial"
                    else {}
                ),
                "sdkOver": {
                    arm: effect(batches, arm, metrics)
                    for arm in study.strategies
                    if arm != "sdk"
                },
            }
            for case, batches in rows.items()
        },
    }
    if study.two_line:
        if study.two_line.overlapping:
            result["hotLastOverFirst"] = compare_cases(
                rows, study, "hot-last", "hot-first"
            )
        else:
            result["orderedOverOpposed"] = compare_cases(
                rows, study, "ordered", "opposed"
            )
    if study.mixed or study.two_line:
        result["attempts"] = result["orders"] + sum(
            costs["retries"]
            for batches in rows.values()
            for batch in batches
            for costs in batch.values()
        )
    if study.repeat_of and study.two_line:
        verify_repeat(probe, inputs, trials, expanded, STUDIES[study.repeat_of])
    elif study.repeat_of:
        result["sensitivity"] = repeat_tails(
            probe, inputs, trials, expanded, STUDIES[study.repeat_of]
        )
    return result


def arm_medians(batches, strategies, metrics):
    """Report absolute medians independently of the paired within-round effects."""
    return {
        arm: {metric: median(row[arm][metric] for row in batches) for metric in metrics}
        for arm in strategies
    }


def compare_cases(rows, study, candidate, control, metrics=METRICS):
    """Pair the same implementation within a trial and round under two lock orders."""
    return {
        arm: effect(
            [
                {candidate: a[arm], control: b[arm]}
                for a, b in zip(rows[candidate], rows[control], strict=True)
            ],
            control,
            metrics,
            candidate_arm=candidate,
        )
        for arm in study.strategies
    }


def stockout_cases(rows, study):
    """Pair outcomes under each stock level. Only successful attempts count as orders."""
    cases = {}
    totals = {"placed": 0, "rejected": 0}
    for name, clients, capacity in study.scenarios:
        batches = rows[name]
        metrics = (*METRICS, "attemptsPerSecond", "placedP50Us")
        if study.two_line.quantity:
            metrics += ("unitsPerSecond",)
        if study.two_line.mixed_width:
            metrics += ("linesPerSecond",)
        if study.two_line == order_multi.Schedule.READ_WRITE:
            metrics += ("p99ScheduledUs",)
            if order_multi.READ_LOADS[name]:
                metrics += order_read_write.READ_METRICS
        if capacity < clients or (study.two_line.quantity and capacity < clients * 2):
            metrics += ("rejectedP50Us",)
        counts = {
            key: sum(arm[key] for batch in batches for arm in batch.values())
            for key in totals
        }
        for key, value in counts.items():
            totals[key] += value
        cases[name] = {
            **counts,
            "medians": arm_medians(batches, study.strategies, metrics),
            "sdkOver": {
                arm: effect(batches, arm, metrics)
                for arm in study.strategies
                if arm != "sdk"
            },
        }
    return {
        "sdk": study.revision,
        "attempts": sum(totals.values()),
        **totals,
        "cases": cases,
    }


def scarcity_summary(rows, study):
    """Compare both lock orders at the same stock level."""
    report = stockout_cases(rows, study)
    cases = report["cases"]
    return {
        **report,
        "lastOverFirst": {
            level: compare_cases(
                rows,
                study,
                level + "-last",
                level + "-first",
                tuple(cases[level + "-first"]["medians"]["sdk"]),
            )
            for level in ("full", "limited")
        },
    }


def width_groups(trials, study):
    """Return validated batches in trial and round order for each lock-count case."""
    groups = rotation_groups(study)
    for trial, name in enumerate(study.trials):
        for case, batch in checked(trials[name], trial, True, study):
            groups[case].append(batch)
    return groups


def width_summary(trials, study, groups):
    """Keep the post-run wire profiles separate from the paired direct measurements."""
    result = {
        "sdk": study.revision,
        "orders": sum(map(len, groups.values())) * matrix.COUNT * len(study.strategies),
        "cases": {
            case: {
                "medians": arm_medians(rows, study.strategies, METRICS),
                "sdkOver": {
                    arm: effect(rows, arm) for arm in study.strategies if arm != "sdk"
                },
            }
            for case, rows in groups.items()
        },
        "profile": order_width.profile(trials, study),
    }
    if study.two_line == order_multi.Schedule.BATCH_LIMIT:
        # Adjacent sizes show the cost of the first spill alongside two one-line controls.
        widths = study.two_line.widths
        result["versusPrevious"] = {
            f"{layout}-{width}": compare_cases(
                groups, study, f"{layout}-{width}", f"{layout}-{previous}"
            )
            for previous, width in pairwise(widths)
            for layout in ("shared", "disjoint")
        }
    else:
        result["versusTwo"] = {
            case: compare_cases(groups, study, case, case.rsplit("-", 1)[0] + "-2")
            for case, _, width in study.scenarios
            if width != 2
        }
        result["nineOverTen"] = {
            layout: compare_cases(groups, study, f"{layout}-9", f"{layout}-10")
            for layout in ("shared", "disjoint")
        }
    return result


def quantity_comparison(probe):
    """Pool the two verified launch rotations without averaging their ratios."""
    return quantity_summary(
        rotation_rows(probe, (QUANTITY, QUANTITY_REVERSE)), QUANTITY
    )


def size_totals(samples):
    """Preserve denominators and wins per basket size, including zero-win groups."""
    return {
        size: {
            key: sum(sample["bySize"][size][key] for sample in samples)
            for key in samples[0]["bySize"][size]
        }
        for size in samples[0]["bySize"]
    }


def mix_summary(trials, study, rows):
    """Compare lock position and basket mix with demand and capacity held constant."""
    report = stockout_cases(rows, study)
    report["profile"] = order_width.profile(trials, study)
    arrivals = study.two_line.scheduled_arrivals
    for name, _, capacity in study.scenarios:
        outcomes = {}
        for arm in study.strategies:
            samples = [batch[arm] for batch in rows[name]]
            wins = [
                sum(slot)
                for slot in zip(*(s["slotWins"] for s in samples), strict=True)
            ]
            outcomes[arm] = {
                "lines": sum(sample["lines"] for sample in samples),
                "bySize": size_totals(samples),
            }
            if arrivals:
                outcomes[arm].update(
                    arrivalRankWins=wins,
                    p99LagUs=median(s["p99LagUs"] for s in samples),
                    p99ScheduledUs=median(s["p99ScheduledUs"] for s in samples),
                )
                if study.two_line.shared_stock:
                    outcomes[arm].update(order_width.shared_totals(samples))
                    if study.two_line == order_multi.Schedule.READ_WRITE:
                        outcomes[arm].update(order_read_write.totals(samples))
                else:
                    outcomes[arm].update(
                        lateWins=sum(wins[capacity:]),
                        cutoff=order_width.cutoff_summary(samples),
                    )
            else:
                outcomes[arm]["slotWins"] = wins
        report["cases"][name]["outcomes"] = outcomes
    metrics = (*METRICS, "linesPerSecond")
    report["lastOverFirst"] = {
        name.removesuffix("-first"): compare_cases(
            rows, study, name.replace("-first", "-last"), name, metrics
        )
        for name in rows
        if name.endswith("-first")
    }
    if study.two_line == order_multi.Schedule.READ_WRITE:
        report["reads"] = sum(
            arm["reads"]
            for case in report["cases"].values()
            for arm in case["outcomes"].values()
        )
        # Pair each load against the same order schedule and lock policy.
        report["overWriteOnly"] = {
            name: compare_cases(
                rows,
                study,
                name,
                f"8ms-0r-{name.rsplit('-', 1)[1]}",
                (*metrics, "p99ScheduledUs"),
            )
            for name, count in order_multi.READ_LOADS.items()
            if count
        }
    if arrivals:
        return report
    report["mixedOverUniform"] = {
        key: compare_cases(rows, study, "mixed-" + key, "uniform-" + key, metrics)
        for key in ("full-first", "full-last", "limited-first", "limited-last")
    }
    return report


def quantity_summary(rows, study):
    """Compare equal total demand by both successful orders and shared units delivered."""
    report = stockout_cases(rows, study)
    for name, batches in rows.items():
        totals = {}
        for arm in study.strategies:
            samples = [batch[arm] for batch in batches]
            totals[arm] = {
                "units": sum(sample["units"] for sample in samples),
                "remaining": sum(sample["remaining"] for sample in samples),
                "bySize": size_totals(samples),
            }
        report["cases"][name]["outcomes"] = totals
    report["mixedOverUniform"] = {
        level: compare_cases(
            rows,
            study,
            f"mixed-{level}",
            f"uniform-{level}",
            (*METRICS, "attemptsPerSecond", "unitsPerSecond"),
        )
        for level in ("limited", "full")
    }
    return report


def traffic_summary(rows, study):
    """Compare scheduling and stock distribution while keeping the number of commits fixed."""
    report = stockout_cases(rows, study)
    for name, batches in rows.items():
        report["cases"][name]["medianOverlappingGroups"] = {
            arm: median(batch[arm]["overlaps"] for batch in batches)
            for arm in study.strategies
        }
    metrics = (*METRICS, "placedP50Us", "rejectedP50Us")
    report["flowOverWave"] = {
        stock: compare_cases(rows, study, "flow-" + stock, "wave-" + stock, metrics)
        for stock in ("even", "clustered")
    }
    report["clusteredOverEven"] = {
        mode: compare_cases(rows, study, mode + "-clustered", mode + "-even", metrics)
        for mode in ("wave", "flow")
    }
    return report


def traffic_comparison(probe):
    """Pool both validated rotations and count per-buyer wins within each 16-request batch."""
    rows = rotation_rows(probe, (FLOW, FLOW_REVERSE))
    report = traffic_summary(rows, FLOW)
    for name, clients, _ in FLOW.scenarios:
        by_arm = {}
        for arm in FLOW.strategies:
            batches = [group[arm] for group in rows[name]]
            wins = [n for batch in batches for n in batch["buyerWins"]]
            by_arm[arm] = {
                "buyers": len(wins),
                "winsHistogram": [
                    wins.count(n) for n in range(matrix.COUNT // clients + 1)
                ],
                "placed": sum(wins),
            }
            if name.endswith("-even"):
                by_arm[arm]["earliestHalfPlaced"] = sum(
                    batch["earlyWins"] for batch in batches
                )
        report["cases"][name]["buyerOutcomes"] = by_arm
    return report


def scarcity_comparison(probe):
    """Pool both verified rotations of the same stockout workload."""
    return scarcity_summary(
        rotation_rows(probe, (SCARCITY, SCARCITY_REVERSED)), SCARCITY
    )


def length_summary(rows, strategies):
    """Compare entire short and long batches, keeping the same eight buyers per wave."""
    return {
        "orders": sum(n * len(group) * len(strategies) for n, group in rows.items()),
        "lengths": {
            str(n): {
                "medians": arm_medians(group, strategies, METRICS),
                "sdkOverEf": effect(group, "ef"),
                "sensitivity": wave_effect(group, strategies),
            }
            for n, group in rows.items()
        },
    }


def wave_effect(batches, strategies):
    """Pair the untrimmed and post-first-wave p99 without changing the headline statistic."""
    return {
        "firstWaveTails": {
            arm: sum(row[arm]["firstWaveTail"] for row in batches) for arm in strategies
        },
        "sdkOver": {
            arm: {
                key: compare(
                    [r["sdk"][key] for r in batches], [r[arm][key] for r in batches]
                )
                for key in ("p99Us", "laterP99Us")
            }
            for arm in strategies
            if arm != "sdk"
        },
    }


def rotation_groups(study):
    """Allocate one list per expected case or batch length before reading samples."""
    if study.two_line.by_length:
        return {length: [] for length in order_multi.LENGTHS}
    return {name: [] for name, _, _ in study.scenarios}


def rotation_rows(probe, studies):
    """Verify each rotation, including repeat provenance, before grouping paired batches."""
    rows = rotation_groups(studies[0])
    for study in studies:
        if (
            study.revision != studies[0].revision
            or study.strategies != studies[0].strategies
        ):
            raise ValueError("Mismatched study inputs")
        folder = probe / study.folder / "validated"
        inputs = read_json(folder / "inputs.json")
        if inputs["sdk"] != study.revision or "environment" in inputs:
            raise ValueError("Unexpected pipeline build")
        trials = matrix.verified_trials(
            folder, probe / "matrix", inputs_for(probe, study), study.trials
        )
        if study.repeat_of:
            verify_repeat(probe, inputs, trials, True, STUDIES[study.repeat_of])
        for index, name in enumerate(study.trials):
            for case, batch in checked(trials[name], index, True, study):
                rows[case].append(batch)

    return rows


def stock_tail_report(probe, studies):
    """Keep all attempts in scores and isolate reset sensitivity as a separate comparison."""
    if not studies or any(
        s.two_line
        not in (order_multi.Schedule.SCARCITY, order_multi.Schedule.SCARCITY_REVERSED)
        for s in studies
    ):
        raise ValueError("Expected uninterrupted stockout studies")
    rows = rotation_rows(probe, studies)
    report = scarcity_summary(rows, studies[0])
    for case, group in rows.items():
        report["cases"][case]["sensitivity"] = {
            **wave_effect(group, studies[0].strategies),
            "rejectedTails": {
                arm: sum(batch[arm]["rejectedTail"] for batch in group)
                for arm in studies[0].strategies
            },
        }
    return report


def wave_report(probe, studies):
    """Measure sensitivity to the first eight requests without changing full-batch scores."""
    if not studies or any(
        study.two_line
        not in (order_multi.Schedule.OVERLAP, order_multi.Schedule.OVERLAP_REVERSED)
        for study in studies
    ):
        raise ValueError("Expected uninstrumented overlap studies")
    rows = rotation_rows(probe, studies)
    return wave_effect(rows["hot-last"], studies[0].strategies)


def pipeline_comparison(probe, studies=(PIPELINED, PIPELINE_REVERSED), *, repeats=()):
    """Pool verified rotations by workload, retaining trial boundaries for each paired ratio."""
    forward, reverse = studies
    if (
        (forward.two_line, reverse.two_line)
        not in (
            (order_multi.Schedule.PIPELINED, order_multi.Schedule.REVERSED),
            (order_multi.Schedule.OVERLAP, order_multi.Schedule.OVERLAP_REVERSED),
        )
        or forward.strategies != reverse.strategies
        or forward.revision != reverse.revision
    ):
        raise ValueError("Mismatched pipeline rotations")
    if repeats and tuple(STUDIES.get(run.repeat_of) for run in repeats) != (
        reverse,
        forward,
    ):
        raise ValueError("Expected a repeat in reverse collection order")
    rows = rotation_rows(probe, (*studies, *repeats))

    def comparison(batches):
        """Compare the pipeline to each concurrent control using within-round ratios."""
        return {
            "orders": len(batches) * matrix.COUNT * len(forward.strategies),
            "sdkOver": {
                arm: effect(batches, arm) for arm in forward.strategies if arm != "sdk"
            },
            "batchedOverEf": effect(batches, "ef", candidate_arm="batched"),
        }

    if forward.two_line.overlapping:
        return {
            "sdk": forward.revision,
            "cases": {
                name: {
                    **comparison(batches),
                    "medians": arm_medians(batches, forward.strategies, METRICS),
                }
                for name, batches in rows.items()
            },
            "hotLastOverFirst": compare_cases(rows, forward, "hot-last", "hot-first"),
        }
    return {
        "sdk": forward.revision,
        "scenario": "ordered",
        **comparison(rows["ordered"]),
    }


def replay(probe, study=CREATIONS):
    """Reject different builds across trace schedules or any stale archived summary."""
    reports = {}
    binaries = None
    for name, expanded in study.schedules.items():
        folder = probe / study.folder / name
        assemblies = read_json(folder / "inputs.json")["binaries"]
        if binaries is not None and assemblies != binaries:
            raise ValueError("Different builds between schedules")
        binaries = assemblies
        reports[name] = summarize(probe, folder, expanded, study)
        if reports[name] != read_json(folder / "summary.json"):
            raise ValueError("Stale batch comparison")
    return reports


def build(probe, sdk, work, study):
    """Apply control switches only to the exported SDK and build the matching driver."""
    gate.export_sdk(sdk, study.revision, work / "sdk")
    for name in study.sdk_patches:
        run("git", "apply", probe / name, cwd=work / "sdk")
    source = probe / "matrix"
    if study.sources:
        # Keep historical sources unchanged and hash the added files independently.
        staged = work / "source" / source.name
        shutil.copytree(source, staged, ignore=shutil.ignore_patterns("bin", "obj"))
        for name in study.sources:
            shutil.copy2(probe / name, staged)
        source = staged
    return gate.build(source, work, patch=patches(probe, study))


def planner_clients(probe, sdk, work, studies):
    """Compile both pins and isolate the changed PostgreSQL adapter in the same driver."""
    clients = []
    for study in studies:
        build_root = work / study.folder / "build"
        build_root.mkdir(parents=True)
        clients.append(build(probe, sdk, build_root, study))
    original, updated = clients
    isolated = work / "candidate"
    shutil.copytree(original.parent, isolated)
    shutil.copy2(updated.parent / ADAPTER, isolated / ADAPTER)
    return original, isolated / original.name


def capture_pair(probe, work, clients, studies):
    """Alternate old/new process order across fresh databases and preserve assembly identities."""
    old, new = studies
    if old.trials != new.trials or len(old.trials) % 2:
        raise ValueError("Expected matched, balanced trials")
    roots = [work / study.folder for study in studies]
    for root in roots:
        (root / "validated").mkdir(parents=True)
    order = []
    for index, name in enumerate(old.trials):
        for slot in (0, 1) if index % 2 == 0 else (1, 0):
            study, root = studies[slot], roots[slot]
            print("Native", study.folder, name, flush=True)
            matrix.capture_trial(
                clients[slot],
                root / name,
                root / "validated" / f"{name}.json.gz",
                index,
                "multi",
            )
            order.append([study.revision, name])
    for study, client, root in zip(studies, clients, roots, strict=True):
        folder = root / "validated"
        manifest = matrix.trial_manifest(
            probe / "matrix", client, study.revision, inputs_for(probe, study)
        )
        manifest["order"] = order
        manifest["trials"] = {
            file.name: matrix.sha(file) for file in sorted(folder.glob("*.json.gz"))
        }
        dump(folder / "inputs.json", manifest)


def validate_pair(manifests, studies):
    """Require the same driver and dependencies, distinct adapters and balanced trial order."""
    left, right = manifests
    before, after = studies
    expected = [
        [study.revision, name]
        for i, name in enumerate(before.trials)
        for study in (studies if i % 2 == 0 else reversed(studies))
    ]
    if any(m["order"] != expected for m in manifests):
        raise ValueError("Unexpected planner trial order")
    if before.trials != after.trials or left["sources"] != right["sources"]:
        raise ValueError("Different planner workloads")
    a, b = left["binaries"], right["binaries"]
    if a.keys() != b.keys() or {k for k in a if a[k] != b[k]} != {ADAPTER}:
        raise ValueError("Expected only the PostgreSQL adapter to change")


def planner_report(probe, root, pair=WIDTH_PAIR, *, archive=False):
    """Pair equal schedules in adjacent fresh processes, also measuring control-arm drift."""
    studies = pair.before, pair.after
    folders = [root / study.folder / "validated" for study in studies]
    runs = [
        verified_inputs(probe, folder, study)
        for folder, study in zip(folders, studies, strict=True)
    ]
    validate_pair([manifest for _, manifest in runs], studies)
    baseline, candidate = (trials for trials, _ in runs)
    fields = ["postgresImage", "runtimes", "checks", "client"]
    if pair.after.two_line == order_multi.Schedule.BATCH_LIMIT:
        fields.append("conflicts")
    for name in pair.after.trials:
        for field in fields:
            if baseline[name][field] != candidate[name][field]:
                raise ValueError(f"Planner comparison changed {field}")
    groups = [
        width_groups(trials, study)
        for (trials, _), study in zip(runs, studies, strict=True)
    ]
    changes = {}
    for case, _, _ in pair.after.scenarios:
        matched = list(zip(groups[0][case], groups[1][case], strict=True))
        changes[case] = {
            arm: effect(
                [{"baseline": a[arm], "sdk": b[arm]} for a, b in matched], "baseline"
            )
            for arm in pair.after.strategies
        }
    reports = {
        folder / "summary.json": width_summary(trials, study, rows)
        for (trials, _), study, rows, folder in zip(
            runs, studies, groups, folders, strict=True
        )
    }
    report = {
        "before": pair.before.revision,
        "after": pair.after.revision,
        "orders": sum(item["orders"] for item in reports.values()),
        "afterOverBefore": changes,
    }
    reports[root / pair.report] = report
    for path, result in reports.items():
        if archive:
            dump(path, result)
        elif read_json(path) != result:
            raise ValueError(f"Stale planner comparison in {path}")
    return report


def collect_planner(probe, sdk, work, pair):
    """Collect the two isolated builds in a new scratch directory and verify all evidence."""
    work.mkdir()
    studies = pair.before, pair.after
    clients = planner_clients(probe, sdk, work, studies)
    capture_pair(probe, work, clients, studies)
    return planner_report(probe, work, pair, archive=True)


def isolation_policy(study):
    """Choose the required host and guest checks for a scheduled study."""
    if study.two_line and study.two_line.quiet_host:
        return order_isolation.QuietHost
    if study.two_line and study.two_line.isolated:
        return order_isolation.Isolated
    return None


def collect(probe, sdk, work, study=CREATIONS, *, reuse=None):
    """Build once outside the checkout and preserve each schedule without replacing archives."""
    if study.repeat_of and reuse is None:
        raise ValueError(
            f"Use --reuse with the original {study.repeat_of} work directory"
        )
    if reuse is not None:
        if not study.repeat_of or sdk is not None:
            raise ValueError("Only repeat studies can reuse their original build")
        client = build_output(reuse / "matrix")
        base = STUDIES[study.repeat_of]
        schedule = "validated" if base.two_line else "ordinary"
        original = read_json(probe / base.folder / schedule / "inputs.json")
        if matrix.binaries(client) != original["binaries"]:
            raise ValueError("Changed repeat assemblies")
    work.mkdir()
    if reuse is None:
        client = build(probe, sdk, work, study)
    source = probe / "matrix"
    overlays = inputs_for(probe, study)
    reports = {}
    for name, expanded in study.schedules.items():
        root = work / name
        root.mkdir()
        folder = matrix.capture_trials(
            source,
            client,
            root,
            study.revision,
            overlays,
            study.trials,
            "multi" if study.two_line else str(expanded),
            server_args=study.server_args,
            isolation=isolation_policy(study),
        )
        reports[name] = summarize(probe, folder, expanded, study)
        dump(folder / "summary.json", reports[name])
    return reports


def main():
    """Replay archived results or collect to a new path from a checkout or pinned build."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    build_from = parser.add_mutually_exclusive_group()
    build_from.add_argument("--sdk", type=Path)
    build_from.add_argument(
        "--reuse", type=Path, help="Original build directory for a repeat"
    )
    parser.add_argument("--work", type=Path)
    parser.add_argument("--study", choices=STUDIES, default="batching")
    parser.add_argument(
        "--check-budgets",
        action="store_true",
        help="Require matched EF evidence on both full schedules and enforce placement budgets",
    )
    args = parser.parse_args()
    study = STUDIES[args.study]
    if args.check_budgets and (
        study.control != "evidence" or study.tail or study.schedules != SCHEDULES
    ):
        parser.error("Budgets require the full EF evidence comparison")
    probe = args.probe.resolve()
    if pair := PLANNER_PAIRS.get(args.study):
        if not (args.sdk or args.reuse or args.work):
            report = planner_report(probe, probe, pair)
        elif args.sdk and args.work and not args.work.resolve().is_relative_to(probe):
            report = collect_planner(
                probe, args.sdk.resolve(), args.work.resolve(), pair
            )
        else:
            parser.error(
                "Use --sdk and a new --work directory outside the probe together"
            )
        print(f"Verified {report['orders']:,} placements across both planner revisions")
        return
    if not (args.sdk or args.reuse or args.work):
        reports = replay(probe, study)
        if study is WRITE_DISPATCH:
            count = reports["validated"]["pairs"]
            print(f"Verified {count:,} paired prepared write timings")
        elif study.two_line and (
            study.two_line.scarcity
            or study.two_line.traffic
            or study.two_line.fairness
            or study.two_line.mixed_width
        ):
            totals = reports["validated"]
            if "reads" in totals:
                print(f"Verified {totals['reads']:,} inventory reads")
            print(
                f"Verified {totals['attempts']:,} attempts ({totals['placed']:,} placed, {totals['rejected']:,} rejected)"
            )
        else:
            print(
                f"Verified {sum(report['orders'] for report in reports.values()):,} placements"
            )
    elif (
        (args.sdk or args.reuse)
        and args.work
        and not args.work.resolve().is_relative_to(probe)
    ):
        reports = collect(
            probe,
            args.sdk and args.sdk.resolve(),
            args.work.resolve(),
            study,
            reuse=args.reuse,
        )
    else:
        parser.error(
            "Use --sdk or --reuse and a new --work directory outside the probe together"
        )
    if args.check_budgets:
        order_budgets.check(reports)
        print("Placement performance budgets passed")


if __name__ == "__main__":
    main()
