"""Order Details build recipes and the published SDK revisions they compare."""

from dataclasses import dataclass

TUPLE = "514bf0b827d58740b1dc368d51e3ada4c1b4a0fe"
COMPACT = "dea9eaa72a61d69509cfd70c5756a4bf8bb1b0a8"
ALIGNED = "f5239409b514c98ccaea8feaaaf8e0b5ee057075"
ADAPTER = "Cohesive.Adapters.Postgres.dll"
LABELS = ("conventional", "cohesive", "direct")
STREAMING = ("conventional", "cohesive", "stream", "direct")
KEYS = ("small", "wide")
ALL_KEYS = (*KEYS, "random")
ROUNDS = 12
PROVIDER = ("conventional", "decode", "direct")
COLLATIONS = ("conventional", "default_collation", "c_collation")
KEYED = "PrepareKeyedWebJson(omitRepeatedFields: false, inferPresence: true)"


@dataclass(frozen=True)
class Experiment:
    """Accumulate files and patches along the lineage. Each recipe sets its own labels and schedule."""

    parent: str | None = None
    files: tuple[str, ...] = ()
    # Common patches apply to both hosts. Other patches affect only the SDK service.
    common: tuple[str, ...] = ()
    patches: tuple[str, ...] = ()
    # Independently built controls use the frozen application and their own patch.
    builds: tuple[tuple[str, str], ...] = ()
    reader: str | None = None
    guard: str | None = None
    query: str | None = None
    chunks: bool | None = None
    layout: bool = False
    tool: str = ""
    lookup: str | None = None
    projection: str = ""
    flatten: bool = False
    rounds: int = ROUNDS
    keys: tuple[str, ...] = KEYS
    plans: bool = False
    ratios: tuple[str, str, str] = (
        "vsPrevious",
        "vsConventional",
        "previousVsConventional",
    )
    selectable: bool = True
    # Each adapter step gives the output label, manifest name and incremental patch.
    variants: tuple[tuple[str, str, str], ...] = ()
    manifest: str = ""
    revision: str = ""
    baseline: str = ""
    prototype: str = ""
    labels: tuple[str, ...] = LABELS
    # A historical manifest names its treatment field and two values explicitly.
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


# Historical SDK sources included local edits. These metadata-only recipes are
# available for verification and cannot be selected by the build CLI.
DEVELOPMENT = "dd90c20983d7e85d94ca18d5c8a6f9c231cf5be0"
VERSIONS = ("version", "baseline", "fused")

REGISTRY = {
    "archive-hot": Experiment(
        selectable=False,
        revision=DEVELOPMENT,
        labels=PROVIDER,
        reader_identity=VERSIONS,
    ),
    "archive-order": Experiment(
        selectable=False,
        revision=DEVELOPMENT,
        labels=PROVIDER,
        keys=ALL_KEYS,
        reader_identity=VERSIONS,
    ),
    "archive-partition": Experiment(
        selectable=False,
        revision=DEVELOPMENT,
        labels=PROVIDER,
        keys=ALL_KEYS,
        plans=True,
        reader_identity=("partitionCollation", "default", "C"),
        same_adapter=True,
    ),
    "locked": Experiment(
        selectable=False,
        files=("postgres.mjs", "runprobe.py", "limits.py", "summarize.py"),
        reader="direct.patch",
        builds=(("cohesive", ""),),
    ),
    "generated": Experiment(
        "locked",
        files=("generated/guard.py", "generated/guard.patch"),
        query="Query",
        selectable=False,
        reader="generated/compiled.patch",
        builds=(("cohesive", "generated/generic.patch"),),
    ),
    "streaming": Experiment(
        "generated",
        files=("streaming/allocations.py", "streaming/allocations.patch"),
        labels=STREAMING,
        query="QueryWithStreamingProjection",
        patches=("streaming/stream.patch", "streaming/fuse.patch"),
        reader="",
        builds=(
            ("cohesive", "generated/compiled.patch"),
            ("stream", "streaming/stream.patch"),
        ),
    ),
    "commands": Experiment(
        "streaming",
        files=("fixed-cost/stages.patch",),
        manifest="variants.json",
        labels=STREAMING,
        variants=(
            ("direct", "positional", ""),
            ("stream", "cached", "fixed-cost/cached.patch"),
            ("cohesive", "baseline", "fixed-cost/baseline.patch"),
        ),
    ),
    "sql": Experiment(
        "streaming",
        files=("sql/plans.py",),
        manifest="sql-variants.json",
        variants=(
            ("direct", "folded", ""),
            ("cohesive", "baseline", "sql/baseline.patch"),
        ),
    ),
    "indexes": Experiment(
        "streaming",
        files=(
            "indexes/layout.mjs",
            "indexes/measure.py",
            "indexes/diagnose.py",
            "sql/plans.py",
        ),
        common=("indexes/{label}.patch",),
        layout=True,
        labels=("conventional", "direct"),
    ),
    "lowering": Experiment(
        "indexes",
        files=("lowering/compare.py",),
        manifest="lowering.json",
        labels=("conventional", "prior", "equality", "limit", "direct"),
        variants=(
            ("direct", "both", ""),
            ("equality", "equality", "lowering/parameter.patch"),
            ("prior", "prior", "lowering/nullsafe.patch"),
            ("limit", "limit", "-lowering/parameter.patch"),
        ),
    ),
    "web-json": Experiment(
        "indexes",
        files=("json/compare_json.py", "json/allocations.patch"),
        patches=("json/writer.patch",),
        guard="PrepareWebJson()",
    ),
    "profile": Experiment(
        "web-json",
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
    ),
    "factor": Experiment(
        "profile",
        files=("factor/compare_factor.py", "factor/wire.mjs"),
        reader="factor/factor.patch",
        projection="grouped",
        labels=("conventional", "cohesive", "flat", "direct"),
        chunks=True,
        guard="PrepareWebJson(factorParent: true)",
    ),
    "keyed": Experiment(
        "factor",
        reader="keyed/keyed.patch",
        projection="keyed",
        labels=("conventional", "flat", "grouped", "decode", "direct"),
        rounds=10,
        guard="PrepareKeyedWebJson()",
    ),
    "provider": Experiment(
        "factor",
        files=(
            "provider/sample.py",
            "covering/study_cover.py",
            "covering/covering.mjs",
        ),
        reader="provider/provider.patch",
        projection="compact",
        labels=PROVIDER,
        guard=KEYED,
    ),
    "flatten": Experiment(
        "provider",
        files=("flatten/compare_rounds.py",),
        reader="flatten/flatten.patch",
        projection="compact",
        labels=PROVIDER,
        flatten=True,
        guard="PrepareKeyedWebJson(omitRepeatedFields: false, inferPresence: true, flattenJoins: true)",
    ),
    "prepared": Experiment(
        "provider",
        files=("hot/compare_hot.py",),
        common=("hot/prepared.patch",),
        reader="hot/reader.patch",
        lookup="hot/LookupProbe.cs.in",
        selectable=False,
        labels=PROVIDER,
    ),
    "hot": Experiment(
        "prepared",
        revision=TUPLE,
        baseline=TUPLE,
        prototype="hot/fusion.patch",
        labels=PROVIDER,
    ),
    "order": Experiment(
        "prepared",
        files=("order/compare_finish.py", "order/Finish"),
        revision=COMPACT,
        labels=PROVIDER,
        keys=ALL_KEYS,
        baseline=TUPLE,
    ),
    "partition": Experiment(
        "prepared",
        revision=ALIGNED,
        baseline=COMPACT,
        labels=COLLATIONS,
        keys=ALL_KEYS,
        plans=True,
        ratios=("cVsDefault", "cVsConventional", "defaultVsConventional"),
    ),
}


def lineage(name):
    """Return parent-first steps for a known recipe. Reject cycles before building."""
    chain = []
    while name:
        if name in chain:
            raise ValueError("Cyclic experiment inheritance")
        chain.append(name)
        name = REGISTRY[name].parent
    return tuple(reversed(chain))


def inherited(name, field):
    """Resolve an inherited option from the nearest explicit declaration."""
    for step in reversed(lineage(name)):
        value = getattr(REGISTRY[step], field)
        if value is not None:
            return value
    return None


def service_patches(name, label):
    """Resolve the patches for a standalone control or either main service."""
    builds = dict(REGISTRY[name].builds)
    if label in builds:
        return [builds[label]] if builds[label] else []
    conventional = label == "conventional"
    role = "conventional" if conventional else "direct"
    patches = []
    for step in lineage(name):
        spec = REGISTRY[step]
        patches.extend(path.format(label=role) for path in spec.common)
        if not conventional:
            patches.extend(spec.patches)
    reader = inherited(name, "reader")
    if reader and not conventional:
        patches.append(reader)
    return patches
