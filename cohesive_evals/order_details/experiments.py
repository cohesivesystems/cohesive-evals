"""Order Details build recipes and the published SDK revisions they compare."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import Enum, auto
from types import MappingProxyType

BUILD = (
    "-c",
    "Release",
    "-m:1",
    "-nr:false",
    "-p:UseSharedCompilation=false",
    "-p:NuGetAudit=false",
)

TUPLE = "ac68738e382bec15c1dbdc54b8ed12b1c35f4b43"
COMPACT = "631a137a29934a606004a97283fd5f83ba140026"
ALIGNED = "5067a6653fe349135beba517eef6d6499e5585ec"
COLUMN_EQUALITY = "8fd5bc5c0fce46bb4331e0e008d0c3ae11f74246"
BUFFERED = "5c36bcde1ba4c86125f09eed9f71ecbc61390df6"
TYPED_BINDING = "187b3539c7d980f98638ef293b20ba094bde4671"
EXECUTION = "9f17eda8b7f7ad34f2f4038aab6024194f8af226"
SCRATCH = "e168de6084d35595d0f70d8c4308483aa16abd0c"
FIXED_IDENTITY = "19d674595ae3987117adf1ffece4ca2a798706a7"
REQUEST_SCOPE = "d8af7db6378d1f466500226b82cc7f814557af73"
PRINCIPAL_BUILDS = MappingProxyType(
    {
        "scoped": REQUEST_SCOPE,
        "deferred": "5dd18acd9deec136ddb1db3208b1cf9999a8d4b6",
        "flow": "02fa7e101f09b225831c0f3c2981f85d1b910620",
    }
)
REBOUND = "d5321f3541d78002f1ee310830c09af0447666d9"
QUEUED = "a4818ccf6653b967c600a9fcd5bf0a18ae036994"
PARALLEL = "7319d23869a4feb7fe058b4ba6a6c6a76c3b6059"
ASYNC_STATE = "51b28dc41cfe16730f31d602d41f10685c02992a"
ORIGINAL_COMPACT = "dea9eaa72a61d69509cfd70c5756a4bf8bb1b0a8"
ORIGINAL_ALIGNED = "f5239409b514c98ccaea8feaaaf8e0b5ee057075"
ADAPTER = "Cohesive.Adapters.Postgres.dll"
LABELS = ("conventional", "cohesive", "direct")
STREAMING = ("conventional", "cohesive", "stream", "direct")
KEYS = ("small", "wide")
ALL_KEYS = (*KEYS, "random")
ROUNDS = 12
PROVIDER = ("conventional", "decode", "direct")
COLLATIONS = ("conventional", "default_collation", "c_collation")
KEYED = "PrepareKeyedWebJson(omitRepeatedFields: false, inferPresence: true)"


class Projection(Enum):
    """Distinguish the wire formats verified by the projection study."""

    GROUPED = auto()
    KEYED = auto()
    COMPACT = auto()


@dataclass(frozen=True)
class Lookup:
    """Expected SQL sources and positional parameter types for one host."""

    tables: tuple[str, ...]
    types: tuple[str, ...]
    sql_sha256: str
    sdk_mapping: bool
    partition_collation: str | None = None


# All four archives recorded the same two statements, before source metadata was captured.
CONVENTIONAL = Lookup(
    ("public.orders", "public.reservations", "public.inventory"),
    ("text",),
    "28d37357bcd5d6aff8f1680c880ca4887e7aef3f350ed36b9e36af8132cd7040",
    sdk_mapping=False,
)
COHESIVE = Lookup(
    (
        "public.cohesive_orders",
        "public.cohesive_reservations",
        "public.cohesive_inventory",
    ),
    ("text", "text", "boolean", "boolean"),
    "af99aeea3eda30add2b258d7b7c84744a01d0d71f5c5b44b87a18234fb719896",
    sdk_mapping=True,
    partition_collation="default",
)
# From the reviewed control statement, dropping only the four COLLATE clauses
# around the two order lookup operands and their parameters.
COLUMN_LOOKUP = replace(
    COHESIVE,
    sql_sha256="a84b71cf02536de9238d411ea979cf56beb0147d262f53e1d2fa8d41b976ae56",
)
# Reviewed preflight capture. The flattened projection drops only the two
# trailing boolean witnesses and retains the complete primary-key predicate.
INLINE_LOOKUP = replace(
    COLUMN_LOOKUP,
    types=("text", "text"),
    sql_sha256="399ceb938ee9b92541791c4a086e6b08f878e7fcd25b072e7360c4d023d873af",
)
ALIGNED_LOOKUP = replace(COHESIVE, partition_collation="C")


@dataclass(frozen=True)
class Study:
    """Describe an ordered comparison, its independent expectations and SDK provenance."""

    labels: tuple[str, ...] = LABELS
    keys: tuple[str, ...] = KEYS
    rounds: int = ROUNDS
    projection: Projection | None = None
    flatten: bool = False
    revision: str = ""
    baseline: str = ""


@dataclass(frozen=True, kw_only=True)
class PreparedStudy(Study):
    """Validate prepared statements by reader name independently of run order."""

    lookups: Mapping[str, Lookup]
    plans: bool = False
    archived: bool = False
    ratios: tuple[str, str, str] = (
        "vsPrevious",
        "vsConventional",
        "previousVsConventional",
    )
    reader_identity: tuple[str, str, str] | None = None
    same_adapter: bool = False
    sessions: tuple[str, ...] = ()

    def __post_init__(self):
        """Require an independent lookup contract for exactly the scheduled readers."""
        if set(self.labels) != self.lookups.keys():
            raise ValueError("Lookup labels disagree with scheduled readers")
        object.__setattr__(self, "lookups", MappingProxyType(dict(self.lookups)))

    @property
    def readers(self):
        """Describe both recorded treatments independently of the measured binaries."""
        field, control, candidate = self.reader_identity or (
            "revision",
            self.baseline,
            self.revision,
        )
        return {self.labels[1]: {field: control}, self.labels[2]: {field: candidate}}


@dataclass(frozen=True)
class Guard:
    """SDK query and optional JSON reader used in the untimed copy."""

    query: str
    reader: str = ""
    chunks: bool = False


@dataclass(frozen=True)
class Variants:
    """Apply incremental adapter patches in the order written to the manifest."""

    manifest: str
    steps: tuple[tuple[str, str, str], ...]


@dataclass(frozen=True)
class Build:
    """Resolved files and patches for a service, its controls and its guard."""

    files: tuple[str, ...] = ()
    shared: tuple[str, ...] = ()
    patches: tuple[str, ...] = ()
    controls: tuple[tuple[str, str], ...] = ()
    reader: str = ""
    guard: Guard | None = None
    layout: bool = False
    tool: str = ""
    lookup: str = ""
    variants: Variants | None = None
    prototype: str = ""

    def extend(self, *, files=(), shared=(), patches=(), **overrides):
        """Append each host's patches in application order. Inherit all other settings unless overridden."""
        return replace(
            self,
            files=self.files + files,
            shared=self.shared + shared,
            patches=self.patches + shared + patches,
            **overrides,
        )

    def service_patches(self, label):
        """Resolve standalone controls or append the selected SDK reader last."""
        controls = dict(self.controls)
        if label in controls:
            return [controls[label]] if controls[label] else []
        if label == "conventional":
            return [path.format(label=label) for path in self.shared]
        patches = [path.format(label="direct") for path in self.patches]
        if self.reader:
            patches.append(self.reader)
        return patches


LEVELS = (1, 8, 32, 64)


@dataclass(frozen=True)
class Load:
    """Describe the client counts and requests in a balanced trial."""

    levels: tuple[int, ...] = LEVELS
    count: int = 2048
    rounds: int = 6
    sessions: tuple[str, ...] = ()


SUSTAINED = Load((32,), 8192, 12)


CONTEXT_BUILDS = {
    "feature": "7a0d5f18ba567b7a7cbe66162cfe22f67160583c",
    "fixed": FIXED_IDENTITY,
}


class Timing(Enum):
    """Choose the timing protocol used by the service and client."""

    NONE = None
    IDLE = "burst/client.patch"
    INGRESS = "dispatch/client.patch"

    @property
    def client_patch(self):
        """Return the client instrumentation required by this wire protocol."""
        return self.value


class Intervention(Enum):
    """Describe the one setting changed on the second leased host."""

    THREAD_POOL = auto()
    NO_GC = auto()


class Comparison(Enum):
    """Select the CLI suite independently of the host intervention."""

    ROUTING = "routing"
    DISPATCH = "dispatch"
    ALLOCATION = "allocation"
    REBIND = "rebind"
    SCOPE = "scope"
    PRINCIPAL = "principal"
    STALLS = "stalls"
    POOLING = "pooling"


@dataclass(frozen=True, kw_only=True)
class ConcurrentStudy:
    """Declare a complete load comparison on a pinned serial fixture."""

    name: str
    comparison: Comparison
    labels: tuple[str, ...]
    candidate: str
    workload: Load = SUSTAINED
    timing: Timing = Timing.NONE
    intervention: Intervention | None = None
    trace_allocations: bool = False
    extra_connections: int = 0
    pooled: tuple[str, ...] = ()
    extra_pairs: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        """Reject unknown readers and ambiguous schedules before collecting data."""
        readers = set(self.labels)
        if len(readers) != len(self.labels) or self.candidate not in readers:
            raise ValueError("Invalid concurrent readers or candidate")
        if not set(self.pooled).issubset(readers - {"conventional"}):
            raise ValueError("Invalid pooled SDK reader")
        if self.workload.sessions or any(
            a == b or a not in readers or b not in readers for a, b in self.extra_pairs
        ):
            raise ValueError("Invalid concurrent sessions or comparisons")

    @property
    def load(self):
        """Count only readers that open explicit sessions."""
        return replace(
            self.workload,
            sessions=tuple(
                label
                for label in self.labels
                if label != "conventional" and label not in self.pooled
            ),
        )

    @property
    def traced(self):
        """Enable the HTTP ingress instrumentation in both service and client."""
        return self.timing is Timing.INGRESS

    @property
    def no_gc(self):
        """Require the same GC policy in service construction and verification."""
        return self.intervention is Intervention.NO_GC


LEASED = ("conventional", "leased")
SCHEDULED = (*LEASED, "threadpool")


@dataclass(frozen=True)
class Experiment:
    """Pair fully resolved build and measurement recipes. Archives have no build."""

    build: Build | None
    study: Study
    selectable: bool = True
    concurrent: tuple[ConcurrentStudy, ...] = ()


# Resolve the build tree at import. Replacing a reader never stacks competing readers.
BASE = Build(files=("postgres.mjs", "runprobe.py", "limits.py", "summarize.py"))
LOCKED = replace(BASE, reader="direct.patch", controls=(("cohesive", ""),))
GUARDED = BASE.extend(files=("generated/guard.py", "generated/guard.patch"))
GENERATED = replace(
    GUARDED,
    guard=Guard("Query"),
    reader="generated/compiled.patch",
    controls=(("cohesive", "generated/generic.patch"),),
)
STREAM_QUERY = "QueryWithStreamingProjection"
FUSED = GUARDED.extend(
    files=("streaming/allocations.py", "streaming/allocations.patch"),
    guard=Guard(STREAM_QUERY),
    patches=("streaming/stream.patch", "streaming/fuse.patch"),
)
STREAM = replace(
    FUSED,
    controls=(
        ("cohesive", "generated/compiled.patch"),
        ("stream", "streaming/stream.patch"),
    ),
)
INDEXED = FUSED.extend(
    files=(
        "indexes/layout.mjs",
        "indexes/measure.py",
        "indexes/diagnose.py",
        "sql/plans.py",
    ),
    shared=("indexes/{label}.patch",),
    layout=True,
)
WEB = INDEXED.extend(
    files=("json/compare_json.py", "json/allocations.patch"),
    patches=("json/writer.patch",),
    guard=Guard(STREAM_QUERY, "PrepareWebJson()"),
)
PROFILE = WEB.extend(
    files=(
        "cpu/Stacks",
        "cpu/profile_readers.py",
        "cpu/native.mjs",
        "cpu/parent_cost.py",
        "cpu/recheck.patch",
        "cpu/summary_cpu.py",
    ),
    shared=("cpu/counter.patch",),
    tool="Stacks",
)
FACTOR = PROFILE.extend(
    files=("factor/compare_factor.py", "factor/wire.mjs"),
    reader="factor/factor.patch",
    guard=Guard(STREAM_QUERY, "PrepareWebJson(factorParent: true)", chunks=True),
)
COMPACT_READER = FACTOR.extend(
    files=("provider/sample.py", "covering/study_cover.py", "covering/covering.mjs"),
    reader="provider/provider.patch",
    guard=Guard(STREAM_QUERY, KEYED, chunks=True),
)
PREPARED = COMPACT_READER.extend(
    files=("hot/compare_hot.py",),
    shared=("hot/prepared.patch",),
    reader="hot/reader.patch",
    lookup="hot/LookupProbe.cs.in",
)

MEASURED = PREPARED.extend(shared=("allocation/counters.patch",))

# Study derivation is independent of how the binaries are built.
DEFAULT = Study()
FOUR_READERS = Study(labels=STREAMING)
PROVIDER_STUDY = Study(labels=PROVIDER, projection=Projection.COMPACT)
PREPARED_STUDY = PreparedStudy(
    labels=PROVIDER,
    projection=Projection.COMPACT,
    lookups={"conventional": CONVENTIONAL, "decode": COHESIVE, "direct": COHESIVE},
)
ORDER_STUDY = replace(PREPARED_STUDY, keys=ALL_KEYS)
PARTITION_STUDY = replace(
    ORDER_STUDY,
    labels=COLLATIONS,
    lookups={
        "conventional": CONVENTIONAL,
        "default_collation": COHESIVE,
        "c_collation": ALIGNED_LOOKUP,
    },
    plans=True,
    ratios=("cVsDefault", "cVsConventional", "defaultVsConventional"),
)
ARCHIVE = replace(
    PREPARED_STUDY,
    archived=True,
    revision="dd90c20983d7e85d94ca18d5c8a6f9c231cf5be0",
    reader_identity=("version", "baseline", "fused"),
)
ARCHIVE_ORDER = replace(ARCHIVE, keys=ALL_KEYS)


def lease_comparison(
    revision, control, candidate, sessions, patches=(), *, concurrent, baseline=None
):
    """Compare leased reads on matched hosts, swapping only the adapter for an SDK pair."""
    return Experiment(
        MEASURED.extend(patches=("npgsql/direct.patch", "io/parallel.patch", *patches)),
        replace(
            ORDER_STUDY,
            labels=("conventional", control, candidate),
            lookups={
                "conventional": CONVENTIONAL,
                control: INLINE_LOOKUP,
                candidate: INLINE_LOOKUP,
            },
            plans=True,
            revision=revision,
            baseline=baseline or revision,
            same_adapter=baseline is None,
            sessions=sessions,
            ratios=(
                candidate + "Vs" + control.title(),
                candidate + "VsConventional",
                control + "VsConventional",
            ),
        ),
        concurrent=concurrent,
    )


def same_lookup(
    control, baseline, candidate, revision, *, lookup=COLUMN_LOOKUP, build=PREPARED
):
    """Compare two published reader implementations with identical prepared SQL."""
    return Experiment(
        build,
        replace(
            ORDER_STUDY,
            labels=("conventional", control, candidate),
            lookups={
                "conventional": CONVENTIONAL,
                control: lookup,
                candidate: lookup,
            },
            plans=True,
            revision=revision,
            baseline=baseline,
        ),
    )


def allocation_studies(comparison, candidate, *, control="leased", additional=()):
    """Measure native counters separately from marked allocation stacks."""
    labels = ("conventional", control, *additional, candidate)
    return (
        ConcurrentStudy(
            name="native",
            comparison=comparison,
            labels=labels,
            candidate=candidate,
            extra_pairs=(
                (control, "conventional"),
                *((label, control) for label in additional),
            ),
        ),
        ConcurrentStudy(
            name="traces",
            comparison=comparison,
            labels=labels,
            candidate=candidate,
            workload=Load((32,), 65536, 1),
            trace_allocations=True,
        ),
    )


REGISTRY = {
    "archive-hot": Experiment(None, ARCHIVE, selectable=False),
    "archive-order": Experiment(None, ARCHIVE_ORDER, selectable=False),
    "archive-partition": Experiment(
        None,
        replace(
            ARCHIVE_ORDER,
            plans=True,
            lookups={**ARCHIVE_ORDER.lookups, "direct": ALIGNED_LOOKUP},
            reader_identity=("partitionCollation", "default", "C"),
            same_adapter=True,
        ),
        selectable=False,
    ),
    "archive-pinned": Experiment(
        None,
        replace(
            PARTITION_STUDY,
            archived=True,
            revision=ORIGINAL_ALIGNED,
            baseline=ORIGINAL_COMPACT,
        ),
        selectable=False,
    ),
    "locked": Experiment(LOCKED, DEFAULT, selectable=False),
    "generated": Experiment(GENERATED, DEFAULT, selectable=False),
    "streaming": Experiment(STREAM, FOUR_READERS),
    "commands": Experiment(
        FUSED.extend(
            files=("fixed-cost/stages.patch",),
            variants=Variants(
                "variants.json",
                (
                    ("direct", "positional", ""),
                    ("stream", "cached", "fixed-cost/cached.patch"),
                    ("cohesive", "baseline", "fixed-cost/baseline.patch"),
                ),
            ),
        ),
        FOUR_READERS,
    ),
    "sql": Experiment(
        FUSED.extend(
            files=("sql/plans.py",),
            variants=Variants(
                "sql-variants.json",
                (
                    ("direct", "folded", ""),
                    ("cohesive", "baseline", "sql/baseline.patch"),
                ),
            ),
        ),
        DEFAULT,
    ),
    "indexes": Experiment(INDEXED, Study(labels=("conventional", "direct"))),
    "lowering": Experiment(
        INDEXED.extend(
            files=("lowering/compare.py",),
            variants=Variants(
                "lowering.json",
                (
                    ("direct", "both", ""),
                    ("equality", "equality", "lowering/parameter.patch"),
                    ("prior", "prior", "lowering/nullsafe.patch"),
                    ("limit", "limit", "-lowering/parameter.patch"),
                ),
            ),
        ),
        Study(labels=("conventional", "prior", "equality", "limit", "direct")),
    ),
    "web-json": Experiment(WEB, DEFAULT),
    "profile": Experiment(PROFILE, DEFAULT),
    "factor": Experiment(
        FACTOR,
        Study(
            labels=("conventional", "cohesive", "flat", "direct"),
            projection=Projection.GROUPED,
        ),
    ),
    "keyed": Experiment(
        replace(
            FACTOR,
            reader="keyed/keyed.patch",
            guard=Guard(STREAM_QUERY, "PrepareKeyedWebJson()", chunks=True),
        ),
        Study(
            labels=("conventional", "flat", "grouped", "decode", "direct"),
            rounds=10,
            projection=Projection.KEYED,
        ),
    ),
    "provider": Experiment(COMPACT_READER, PROVIDER_STUDY),
    "flatten": Experiment(
        COMPACT_READER.extend(
            files=("flatten/compare_rounds.py",),
            reader="flatten/flatten.patch",
            guard=Guard(
                STREAM_QUERY,
                "PrepareKeyedWebJson(omitRepeatedFields: false, inferPresence: true, flattenJoins: true)",
                chunks=True,
            ),
        ),
        replace(PROVIDER_STUDY, flatten=True),
    ),
    "hot": Experiment(
        replace(PREPARED, prototype="hot/fusion.patch"),
        replace(PREPARED_STUDY, revision=TUPLE, baseline=TUPLE),
    ),
    "order": Experiment(
        PREPARED.extend(files=("order/compare_finish.py", "order/Finish")),
        replace(ORDER_STUDY, revision=COMPACT, baseline=TUPLE),
    ),
    "buffered": same_lookup("column_equality", COLUMN_EQUALITY, "buffered", BUFFERED),
    "binding": same_lookup("buffered", BUFFERED, "typed_binding", TYPED_BINDING),
    "rebind": lease_comparison(
        REBOUND,
        "leased",
        "rebound",
        ("leased", "rebound"),
        baseline=FIXED_IDENTITY,
        concurrent=(
            *allocation_studies(Comparison.REBIND, "rebound"),
            ConcurrentStudy(
                name="pooling",
                comparison=Comparison.POOLING,
                labels=("conventional", "pooled", "leased"),
                pooled=("pooled",),
                candidate="leased",
                extra_pairs=(("pooled", "conventional"),),
            ),
            ConcurrentStudy(
                name="ingress",
                comparison=Comparison.STALLS,
                labels=("conventional", "scoped", "flow"),
                candidate="flow",
                timing=Timing.INGRESS,
            ),
            *allocation_studies(
                Comparison.PRINCIPAL, "flow", control="scoped", additional=("deferred",)
            ),
            *allocation_studies(
                Comparison.SCOPE, "scoped", control="rebound", additional=("accessor",)
            ),
        ),
    ),
    "queued": lease_comparison(
        QUEUED,
        "leased",
        "queued",
        ("leased", "queued"),
        ("burst/queued.patch",),
        concurrent=(
            *allocation_studies(Comparison.ALLOCATION, "context"),
            ConcurrentStudy(
                name="native",
                comparison=Comparison.ROUTING,
                labels=LEASED,
                candidate="leased",
            ),
            ConcurrentStudy(
                name="profile",
                comparison=Comparison.DISPATCH,
                labels=SCHEDULED,
                candidate="threadpool",
                timing=Timing.INGRESS,
                intervention=Intervention.THREAD_POOL,
            ),
            ConcurrentStudy(
                name="native",
                comparison=Comparison.DISPATCH,
                labels=SCHEDULED,
                candidate="threadpool",
                intervention=Intervention.THREAD_POOL,
                extra_pairs=(("leased", "conventional"),),
            ),
            ConcurrentStudy(
                name="pause",
                comparison=Comparison.DISPATCH,
                labels=(*LEASED, "nogc"),
                candidate="nogc",
                timing=Timing.INGRESS,
                intervention=Intervention.NO_GC,
            ),
        ),
    ),
    "parallel": lease_comparison(
        PARALLEL,
        "pooled",
        "leased",
        ("leased",),
        concurrent=(
            ConcurrentStudy(
                name="profile",
                comparison=Comparison.ROUTING,
                labels=(*LEASED, "limited"),
                candidate="leased",
                timing=Timing.IDLE,
                extra_connections=1,
            ),
        ),
    ),
    "async-state": same_lookup(
        "scratch",
        SCRATCH,
        "recycled",
        ASYNC_STATE,
        lookup=INLINE_LOOKUP,
        build=MEASURED,
    ),
    "allocation": same_lookup(
        "inline",
        EXECUTION,
        "scratch",
        SCRATCH,
        lookup=INLINE_LOOKUP,
        build=MEASURED,
    ),
    "session": Experiment(
        PREPARED.extend(shared=("npgsql/{label}.patch",)),
        replace(
            ORDER_STUDY,
            labels=("conventional", "pooled", "session"),
            lookups={
                "conventional": CONVENTIONAL,
                "pooled": INLINE_LOOKUP,
                "session": INLINE_LOOKUP,
            },
            plans=True,
            revision=EXECUTION,
            baseline=EXECUTION,
            same_adapter=True,
            sessions=("conventional", "session"),
            ratios=("sessionVsPooled", "sessionVsConventional", "pooledVsConventional"),
        ),
    ),
    "execution": Experiment(
        PREPARED,
        replace(
            ORDER_STUDY,
            labels=("conventional", "typed_binding", "inline"),
            lookups={
                "conventional": CONVENTIONAL,
                "typed_binding": COLUMN_LOOKUP,
                "inline": INLINE_LOOKUP,
            },
            plans=True,
            revision=EXECUTION,
            baseline=TYPED_BINDING,
        ),
    ),
    "equality": Experiment(
        PREPARED,
        replace(
            ORDER_STUDY,
            labels=("conventional", "forced_c", "column_equality"),
            lookups={
                "conventional": CONVENTIONAL,
                "forced_c": COHESIVE,
                "column_equality": COLUMN_LOOKUP,
            },
            plans=True,
            ratios=("columnVsForced", "columnVsConventional", "forcedVsConventional"),
            revision=COLUMN_EQUALITY,
            baseline=COMPACT,
        ),
    ),
    "partition": Experiment(
        PREPARED, replace(PARTITION_STUDY, revision=ALIGNED, baseline=COMPACT)
    ),
}


def concurrent_studies(comparison):
    """Return registered studies in collection order, indexed by suite-local name."""
    selected = {}
    for experiment in REGISTRY.values():
        for study in experiment.concurrent:
            if study.comparison is comparison:
                if study.name in selected:
                    raise ValueError(f"Duplicate {comparison.value} study {study.name}")
                selected[study.name] = study
    return selected
