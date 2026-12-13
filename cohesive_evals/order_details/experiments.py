"""Order Details build recipes and the published SDK revisions they compare."""

from dataclasses import dataclass, replace
from enum import Enum, auto

TUPLE = "550a40d97bc95cbad11369de5976aadd64859530"
COMPACT = "ed04848ac937bf6c83d760d47982827ed1150115"
ALIGNED = "4024a974392e9cca6f083af596f39264a38785f6"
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


CONVENTIONAL = Lookup(("orders", "reservations", "inventory"), ("text",))
COHESIVE = Lookup(
    ("cohesive_orders", "cohesive_reservations", "cohesive_inventory"),
    ("text", "text", "boolean", "boolean"),
)


@dataclass(frozen=True)
class Study:
    """Describe an ordered comparison, its independent expectations and SDK provenance."""

    labels: tuple[str, ...] = LABELS
    keys: tuple[str, ...] = KEYS
    rounds: int = ROUNDS
    projection: Projection | None = None
    flatten: bool = False
    plans: bool = False
    lookups: tuple[Lookup, ...] = ()
    ratios: tuple[str, str, str] = (
        "vsPrevious",
        "vsConventional",
        "previousVsConventional",
    )
    revision: str = ""
    baseline: str = ""
    reader_identity: tuple[str, str, str] | None = None
    same_adapter: bool = False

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
class Build:
    """Resolved files and patches for a service, its controls and its guard."""

    files: tuple[str, ...] = ()
    conventional: tuple[str, ...] = ()
    patches: tuple[str, ...] = ()
    controls: tuple[tuple[str, str], ...] = ()
    reader: str = ""
    guard: str = ""
    query: str = ""
    chunks: bool = False
    layout: bool = False
    tool: str = ""
    lookup: str = ""
    # Each adapter step gives the output label, manifest name and incremental patch.
    variants: tuple[tuple[str, str, str], ...] = ()
    manifest: str = ""
    prototype: str = ""

    def extend(self, *, files=(), common=(), patches=(), **overrides):
        """Append each host's patches in application order. Inherit all other settings unless overridden."""
        return replace(
            self,
            files=self.files + files,
            conventional=self.conventional + common,
            patches=self.patches + common + patches,
            **overrides,
        )

    def service_patches(self, label):
        """Resolve standalone controls or append the selected SDK reader last."""
        controls = dict(self.controls)
        if label in controls:
            return [controls[label]] if controls[label] else []
        if label == "conventional":
            return [path.format(label=label) for path in self.conventional]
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
LOCKED = Build(
    files=("postgres.mjs", "runprobe.py", "limits.py", "summarize.py"),
    reader="direct.patch",
    controls=(("cohesive", ""),),
)
GENERATED = LOCKED.extend(
    files=("generated/guard.py", "generated/guard.patch"),
    query="Query",
    reader="generated/compiled.patch",
    controls=(("cohesive", "generated/generic.patch"),),
)
STREAM = GENERATED.extend(
    files=("streaming/allocations.py", "streaming/allocations.patch"),
    query="QueryWithStreamingProjection",
    patches=("streaming/stream.patch", "streaming/fuse.patch"),
    reader="",
    controls=(
        ("cohesive", "generated/compiled.patch"),
        ("stream", "streaming/stream.patch"),
    ),
)
FUSED = replace(STREAM, controls=())
INDEXED = FUSED.extend(
    files=(
        "indexes/layout.mjs",
        "indexes/measure.py",
        "indexes/diagnose.py",
        "sql/plans.py",
    ),
    common=("indexes/{label}.patch",),
    layout=True,
)
WEB = INDEXED.extend(
    files=("json/compare_json.py", "json/allocations.patch"),
    patches=("json/writer.patch",),
    guard="PrepareWebJson()",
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
    common=("cpu/counter.patch",),
    tool="Stacks",
)
FACTOR = PROFILE.extend(
    files=("factor/compare_factor.py", "factor/wire.mjs"),
    reader="factor/factor.patch",
    chunks=True,
    guard="PrepareWebJson(factorParent: true)",
)
COMPACT_READER = FACTOR.extend(
    files=("provider/sample.py", "covering/study_cover.py", "covering/covering.mjs"),
    reader="provider/provider.patch",
    guard=KEYED,
)
PREPARED = COMPACT_READER.extend(
    files=("hot/compare_hot.py",),
    common=("hot/prepared.patch",),
    reader="hot/reader.patch",
    lookup="hot/LookupProbe.cs.in",
)

# Study derivation is independent of how the binaries are built.
DEFAULT = Study()
FOUR_READERS = Study(labels=STREAMING)
PROVIDER_STUDY = Study(labels=PROVIDER, projection=Projection.COMPACT)
PREPARED_STUDY = replace(PROVIDER_STUDY, lookups=(CONVENTIONAL, COHESIVE, COHESIVE))
ORDER_STUDY = replace(PREPARED_STUDY, keys=ALL_KEYS)
PARTITION_STUDY = replace(
    ORDER_STUDY,
    labels=COLLATIONS,
    plans=True,
    ratios=("cVsDefault", "cVsConventional", "defaultVsConventional"),
)
ARCHIVE = replace(
    PREPARED_STUDY,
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
        replace(PARTITION_STUDY, revision=ORIGINAL_ALIGNED, baseline=ORIGINAL_COMPACT),
        selectable=False,
    ),
    "locked": Experiment(LOCKED, DEFAULT, selectable=False),
    "generated": Experiment(GENERATED, DEFAULT, selectable=False),
    "streaming": Experiment(STREAM, FOUR_READERS),
    "commands": Experiment(
        FUSED.extend(
            files=("fixed-cost/stages.patch",),
            manifest="variants.json",
            variants=(
                ("direct", "positional", ""),
                ("stream", "cached", "fixed-cost/cached.patch"),
                ("cohesive", "baseline", "fixed-cost/baseline.patch"),
            ),
        ),
        FOUR_READERS,
    ),
    "sql": Experiment(
        FUSED.extend(
            files=("sql/plans.py",),
            manifest="sql-variants.json",
            variants=(
                ("direct", "folded", ""),
                ("cohesive", "baseline", "sql/baseline.patch"),
            ),
        ),
        DEFAULT,
    ),
    "indexes": Experiment(INDEXED, Study(labels=("conventional", "direct"))),
    "lowering": Experiment(
        INDEXED.extend(
            files=("lowering/compare.py",),
            manifest="lowering.json",
            variants=(
                ("direct", "both", ""),
                ("equality", "equality", "lowering/parameter.patch"),
                ("prior", "prior", "lowering/nullsafe.patch"),
                ("limit", "limit", "-lowering/parameter.patch"),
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
        replace(FACTOR, reader="keyed/keyed.patch", guard="PrepareKeyedWebJson()"),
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
            guard="PrepareKeyedWebJson(omitRepeatedFields: false, inferPresence: true, flattenJoins: true)",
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
