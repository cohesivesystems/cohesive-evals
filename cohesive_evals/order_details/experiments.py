"""Order Details build recipes and the published SDK revisions they compare."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import Enum, auto
from types import MappingProxyType

TUPLE = "ceab9d13fa29047ed3a10f897f4513e74084e167"
COMPACT = "169fc639efa2c37883ebe894d3c37b6d5be53e50"
ALIGNED = "70bbb8c276fb4f3b6b86cd820df9532a1af23597"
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
    archived_sql_sha256: str
    sdk_mapping: bool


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
)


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


@dataclass(frozen=True)
class Experiment:
    """Pair fully resolved build and measurement recipes. Archives have no build."""

    build: Build | None
    study: Study
    selectable: bool = True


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
        "c_collation": COHESIVE,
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

REGISTRY = {
    "archive-hot": Experiment(None, ARCHIVE, selectable=False),
    "archive-order": Experiment(None, ARCHIVE_ORDER, selectable=False),
    "archive-partition": Experiment(
        None,
        replace(
            ARCHIVE_ORDER,
            plans=True,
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
    "partition": Experiment(
        PREPARED, replace(PARTITION_STUDY, revision=ALIGNED, baseline=COMPACT)
    ),
}
