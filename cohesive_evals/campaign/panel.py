"""Register one matched comparison at a time and retain the denominator when arms stop early."""

from collections import Counter

from ..evidence import sha
from ..evolution import count, index_graph, read
from ..harness.schedule import blocks
from .admission import validate_registration
from .inputs import digest, fingerprint, label


PATHS = {
    "warehouse": ("baseline", "partial-release", "remainder", "ranked", "historical", "search-cutover"),
    "loads": ("baseline", "partial-delivery"),
}


def path_for(track, graph):
    """Allow only the registered linear prefix, even if later tasks exist in the graph."""
    if track not in PATHS:
        raise ValueError("Unknown campaign track")
    path = PATHS[track]
    tasks = {task["id"]: task for task in graph["tasks"]}
    for i, task in enumerate(path):
        parent = None if i == 0 else path[i - 1]
        if task not in tasks or tasks[task]["parent"] != parent:
            raise ValueError(f"Unexpected parent for {task}")
    return path


def inspect_panel(path, repo):
    """Check a development panel against its own checkout without rewriting older records."""
    return _inspect_panel(read(path), repo)


def _inspect_panel(panel, repo):
    """Validate the supplied snapshot and return its identity and active obligations."""
    if (type(panel["version"]) is not int or panel["version"] != 1
            or panel["release"] != "qualification-only" or panel["tracks"].keys() != PATHS.keys()):
        raise ValueError("Unexpected panel version, release or track list")
    root = repo.resolve()

    def locate(name):
        """Resolve a pinned repository file without admitting another checkout via a link."""
        item = root / name
        if item.resolve() != item or not item.is_relative_to(root) or not item.is_file():
            raise ValueError(f"Invalid panel file {name}")
        return item

    for name, expected in panel["inputs"].items():
        if sha(locate(name)) != digest(expected):
            raise ValueError(f"Changed panel input {name}")
    counts = {}
    for track, entry in panel["tracks"].items():
        source = locate(entry["graph"])
        graph = read(source)
        route = path_for(track, graph)
        roles = read(locate(str(source.relative_to(root).with_name("interaction-roles-v1.json"))))
        if (list(route) != entry["path"] or set(route[1:]) != entry["tasks"].keys()
                or not set(entry["tasks"].values()) <= panel["inputs"].keys()
                or sha(source) != entry["graphSha256"] or roles["graphSha256"] != entry["graphSha256"]
                or fingerprint(roles) != entry["roles"]):
            raise ValueError(f"Changed requirements or graph at {track}")
        active = index_graph(graph)
        counts[track] = [len(active[task]) for task in route]
        if [sum(entry["checks"][:n + 1]) for n in range(len(route))] != counts[track]:
            raise ValueError(f"Changed obligation count at {track}")
    return dict(version=1, panel=fingerprint(panel), inputs=len(panel["inputs"]),
                obligations=counts, release=panel["release"])


def check_release(manifest, panel_path, repo):
    """Link the observed track and phase to the independently retained requirement and oracle graph."""
    panel = read(panel_path)
    checked = _inspect_panel(panel, repo)
    plan = manifest["plan"]
    if plan["pins"]["panel"] != checked["panel"]:
        raise ValueError("Unmatched development panel")
    track = panel["tracks"].get(plan["track"])
    if not track or plan["stage"] not in track["tasks"]:
        raise ValueError("Stage outside the registered panel")
    task = track["tasks"][plan["stage"]]
    expected = dict(task=panel["inputs"][task], graph=track["graphSha256"], roles=track["roles"])
    for field, pin in expected.items():
        if plan["pins"][field] != pin:
            raise ValueError(f"Changed {field} for registered stage")


def enroll(manifests, repeats, seed, *, differences=None):
    """Freeze matched slots and an identity for reruns changing only the model generation."""
    if len(manifests) < 2:
        raise ValueError("A matched block requires at least two arms")
    first = manifests[0]["plan"]
    cells = {}
    templates = {}
    varied = set()
    for registration in manifests:
        validate_registration(registration)
        plan = registration["plan"]
        arm = plan["arm"]
        if arm in cells:
            raise ValueError("Repeated arm")
        for key in ("track", "stage", "language", "lineage", "limits", "series", "model"):
            if plan[key] != first[key]:
                raise ValueError(f"Unmatched {key}")
        for key in ("panel", "controller", "task", "verifier", "graph", "roles", "fixture"):
            if plan["pins"][key] != first["pins"][key]:
                raise ValueError(f"Unmatched {key}")
        for key in ("mode", "maxBuilds", "diagnostics"):
            if plan["access"][key] != first["access"][key]:
                raise ValueError(f"Unmatched {key}")
        for key in ("tools", "checks", "semanticTools"):
            if plan["access"][key] != first["access"][key]:
                varied.add(key)
        if plan["familiarityControl"] != first["familiarityControl"]:
            varied.add("familiarityControl")
        cells[arm] = fingerprint(registration)
        # Keep the comparison sensitive to guidance, horizon, harness and reasoning settings.
        templates[arm] = fingerprint(dict(registration, plan=dict(
            plan, model={"reasoning": plan["model"]["reasoning"]})))
    differences = {} if differences is None else differences
    if not isinstance(differences, dict) or differences.keys() != varied:
        raise ValueError(f"Explain exactly the unmatched controls {sorted(varied)}")
    for key, reason in differences.items():
        label(reason, key)
    # Only one generation is scheduled at a time, so the seed keeps its arm order stable.
    generation = fingerprint(first["model"])
    slots = list(blocks([generation], [first["stage"]], sorted(cells), repeats, seed))
    for slot in slots:
        slot["id"] = fingerprint([cells, repeats, seed, slot["id"]])
        slot["model"] = first["model"]
        slot["registration"] = cells[slot["arm"]]
    identity = dict(arms=templates, repeats=repeats, seed=seed, differences=differences)
    return dict(version=1, series=first["series"], lineage=first["lineage"], cells=cells, slots=slots,
                differences=differences, comparison=fingerprint(identity))


def check_attempt(schedule, ticket, manifest, observation):
    """Join controller evidence to one pre-issued attempt, even when repeat packets are identical."""
    for record in (schedule, ticket, observation):
        if type(record["version"]) is not int or record["version"] != 1:
            raise ValueError("Unknown schedule or attempt version")
    if digest(ticket["schedule"]) != fingerprint(schedule):
        raise ValueError("Unexpected schedule")
    label(ticket["attempt"], "attempt identifier")
    key = digest(ticket["slot"])
    slots = [slot for slot in schedule["slots"] if slot["id"] == key]
    if len(slots) != 1:
        raise ValueError("Expected one registered slot")
    slot = slots[0]
    plan = manifest["plan"]
    registration = fingerprint(manifest)
    if (slot["registration"] != registration or ticket["registration"] != registration
            or schedule["cells"].get(plan["arm"]) != registration
            or (slot["arm"], slot["task"], slot["model"]) != (plan["arm"], plan["stage"], plan["model"])):
        raise ValueError("Slot and registration do not match")
    for field in ("registration", "schedule", "slot", "attempt"):
        if observation.get(field) != ticket[field]:
            raise ValueError(f"Observation belongs to another {field}")


def compare(panel, results, control, treatment):
    """Compare strict completions within scheduled pairs, with all missing slots explicit."""
    if control == treatment or not {control, treatment} <= panel["cells"].keys():
        raise ValueError("Expected two enrolled arms")
    expected = {slot["id"]: slot for slot in panel["slots"]}
    if len(expected) != len(panel["slots"]) or not expected:
        raise ValueError("Repeated or empty schedule")
    trials = {}
    for result in results:
        slot = expected.get(result["id"])
        if slot is None or result["id"] in trials or result["registration"] != slot["registration"]:
            raise ValueError("Unregistered, duplicate or replaced attempt")
        if result["strict"] is not None and type(result["strict"]) is not bool:
            raise ValueError("Missing strict disposition")
        trials[result["id"]] = result["strict"]
    pairs = {}
    selected = {key for key in expected if expected[key]["arm"] in {control, treatment}}
    for key in sorted(selected):
        slot = expected[key]
        pair = pairs.setdefault(slot["repeat"], {})
        if slot["arm"] in pair or slot["registration"] != panel["cells"][slot["arm"]]:
            raise ValueError("Changed enrollment")
        pair[slot["arm"]] = trials.get(key)
    if not pairs or any(len(pair) != 2 for pair in pairs.values()):
        raise ValueError("Unbalanced schedule")
    complete = [pair for pair in pairs.values() if None not in pair.values()]
    differences = Counter(int(pair[treatment]) - int(pair[control]) for pair in complete)
    # Bound the whole scheduled comparison without guessing any missing arm's outcome.
    low = sum((p[treatment] or 0) - (1 if p[control] is None else p[control]) for p in pairs.values())
    high = sum((1 if p[treatment] is None else p[treatment]) - (p[control] or 0) for p in pairs.values())
    return dict(pairs=pairs, paired=count(len(complete), len(pairs)), lineage=panel["lineage"],
                scheduledDeltaBounds=[low / len(pairs), high / len(pairs)],
                missing=sorted(selected - trials.keys()),
                unscored=sorted(key for key in selected & trials.keys() if trials[key] is None),
                wins=differences[1], losses=differences[-1], ties=differences[0],
                pairedDelta=(differences[1] - differences[-1]) / len(complete) if complete else None,
                headroom={arm: count(sum(not pair[arm] for pair in complete), len(complete))
                          for arm in (control, treatment)})
