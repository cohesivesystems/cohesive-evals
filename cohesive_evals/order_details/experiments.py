"""Order Details build recipes and the published SDK revisions they compare."""

from dataclasses import dataclass

TUPLE = "514bf0b827d58740b1dc368d51e3ada4c1b4a0fe"
COMPACT = "dea9eaa72a61d69509cfd70c5756a4bf8bb1b0a8"
ALIGNED = "f5239409b514c98ccaea8feaaaf8e0b5ee057075"
PROVIDER = ("conventional", "decode", "direct")
COLLATIONS = ("conventional", "default_collation", "c_collation")
KEYED = "PrepareKeyedWebJson(omitRepeatedFields: false, inferPresence: true)"


@dataclass(frozen=True)
class Experiment:
    """Inherit files and patches. Override complete control sets and reader choices."""

    parent: str | None = None
    files: tuple[str, ...] = ()
    # Common patches apply to both hosts. Other patches affect only the SDK service.
    common: tuple[str, ...] = ()
    patches: tuple[str, ...] = ()
    # Independently built controls use the frozen application and their own patch.
    builds: tuple[tuple[str, str], ...] = ()
    reader: str | None = None
    guard: str | None = None
    controls: tuple[str, ...] | None = None
    # Each adapter step gives the output label, manifest name and incremental patch.
    variants: tuple[tuple[str, str, str], ...] = ()
    manifest: str = ""
    revision: str = ""
    baseline: str = ""
    prototype: str = ""
    labels: tuple[str, ...] = PROVIDER


REGISTRY = {
    "locked": Experiment(
        files=("postgres.mjs", "runprobe.py", "limits.py", "summarize.py"),
        reader="direct.patch",
        builds=(("cohesive", ""),),
    ),
    "generated": Experiment(
        "locked",
        files=("generated/guard.py", "generated/guard.patch"),
        reader="generated/compiled.patch",
        builds=(("cohesive", "generated/generic.patch"),),
    ),
    "streaming": Experiment(
        "generated",
        files=("streaming/allocations.py", "streaming/allocations.patch"),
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
    ),
    "lowering": Experiment(
        "indexes",
        files=("lowering/compare.py",),
        manifest="lowering.json",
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
        controls=("cohesive",),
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
    ),
    "factor": Experiment(
        "profile",
        files=("factor/compare_factor.py", "factor/wire.mjs"),
        reader="factor/factor.patch",
        controls=("cohesive", "flat"),
        guard="PrepareWebJson(factorParent: true)",
    ),
    "keyed": Experiment(
        "factor",
        reader="keyed/keyed.patch",
        controls=("grouped", "flat", "decode"),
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
        controls=("decode",),
        guard=KEYED,
    ),
    "flatten": Experiment(
        "provider",
        files=("flatten/compare_rounds.py",),
        reader="flatten/flatten.patch",
        guard="PrepareKeyedWebJson(omitRepeatedFields: false, inferPresence: true, flattenJoins: true)",
    ),
    "prepared": Experiment(
        "provider",
        files=("hot/compare_hot.py",),
        common=("hot/prepared.patch",),
        reader="hot/reader.patch",
        controls=(),
    ),
    "hot": Experiment(
        "prepared", revision=TUPLE, baseline=TUPLE, prototype="hot/fusion.patch"
    ),
    "order": Experiment(
        "prepared",
        files=("order/compare_finish.py", "order/Finish"),
        revision=COMPACT,
        baseline=TUPLE,
    ),
    "partition": Experiment(
        "prepared", revision=ALIGNED, baseline=COMPACT, labels=COLLATIONS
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
    """Resolve a reader, guard or control set from the nearest explicit declaration."""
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
