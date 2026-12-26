"""Freeze a reviewed participant packet and verify its delivery independently of grading."""

from copy import deepcopy
from dataclasses import replace
from pathlib import Path

from ..harness.budget import CALIBRATION, GROWTH, Meter, uncached
from .inputs import digest, fingerprint, inventory, label


GUIDANCE = {"guide", "instructions", "example", "skill", "tool-catalog"}
INPUTS = GUIDANCE | {"prompt", "starter", "contract", "lock", "dependency", "fixture"}
MODES = {"workspace", "read-only", "opening", "on-demand"}
BUDGETS = {policy.name: policy for policy in (CALIBRATION, GROWTH)}


def natural(value, name, minimum=0):
    """Reject implicit booleans and negative counts or costs."""
    if type(value) is not int or value < minimum:
        raise ValueError(f"Invalid {name}")
    return value


def names(values, field):
    """Check that each named control is explicit and occurs once."""
    if not isinstance(values, list):
        raise ValueError(f"Expected a list of {field}")
    for value in values:
        label(value, field)
    if len(set(values)) != len(values):
        raise ValueError(f"Repeated {field}")


def preparation(record):
    """Validate independently retained skeleton history, including human-only preparation."""
    if record["kind"] not in {"model", "human", "mixed"}:
        raise ValueError("Unknown skeleton author kind")
    label(record["author"], "preparation identity")
    for field in ("promptHashes", "tools", "checks"):
        names(record[field], field)
    if record["kind"] != "human" and not record["promptHashes"]:
        raise ValueError("Missing skeleton prompt history")
    for prompt in record["promptHashes"]:
        digest(prompt)
    for field in ("retries", "costMicrosUSD", "tokens", "elapsedMs", "budgetTokens", "budgetMs"):
        natural(record[field], field)
    if not record["budgetMs"] or not record["elapsedMs"]:
        raise ValueError("Missing preparation time")
    if record["kind"] != "human" and not record["budgetTokens"]:
        raise ValueError("Missing preparation budget")


def fixed_opening(delta, context):
    """Match the 20K Load Search condition once across consecutive turns on one thread."""
    return 358 + delta["outputTokens"] if context is None else uncached(delta)


def policy(limits):
    """Construct the existing counter policy at a preregistered limit."""
    tokens = natural(limits["tokens"], "token limit", 1)
    natural(limits["seconds"], "time limit", 1)
    name = limits["policy"]
    if name == "fixed-opening" and tokens == 20_000:
        return replace(CALIBRATION, name=name, limit=tokens, step=fixed_opening, requires_last=True)
    if name not in BUDGETS:
        raise ValueError("Unknown budget policy or changed fixed-opening condition")
    return replace(BUDGETS[name], limit=tokens)


def validate_access(access):
    """Distinguish available checks and feedback from attempts the participant actually used."""
    for field in ("tools", "semanticTools", "checks"):
        names(access[field], field)
    mode = access["mode"]
    limit = natural(access["maxBuilds"], "build limit")
    if mode not in {"none", "compile", "exercise"} or (mode == "none") != (limit == 0):
        raise ValueError("Inconsistent build access")
    if access["diagnostics"] not in {"none", "status", "full"}:
        raise ValueError("Unsupported diagnostic mode")
    if not limit and access["diagnostics"] != "none":
        raise ValueError("Unavailable build cannot provide diagnostics")


def describe(root, layout):
    """Measure every staged file, including guidance roles, structure and delivery mode."""
    measured = inventory(root)
    if measured.keys() != layout.keys():
        raise ValueError("Missing or unexpected participant inputs")
    artifacts = {}
    for name, value in measured.items():
        role = layout[name]["role"]
        mode = layout[name]["delivery"]
        path = root / name
        artifacts[name] = dict(role=role, delivery=mode, bytes=path.stat().st_size, sha256=value)
        if role in GUIDANCE:
            lines = path.read_text(encoding="utf-8").splitlines()
            # The digest covers all bytes. Section locations describe the author's view.
            artifacts[name].update(lines=len(lines), sections=[
                n for n, line in enumerate(lines, 1) if line.startswith("#")
            ])
    return artifacts


def validate_plan(plan):
    """Reject incomplete or ambiguous registrations even when the packet is no longer staged."""
    if type(plan["version"]) is not int or plan["version"] != 1:
        raise ValueError("Unknown registration version")
    for field in ("owner", "hypothesis", "track", "stage", "language", "arm", "representation",
                  "familiarityControl", "condition", "lineage"):
        label(plan[field], field)
    if plan["series"] not in {"fixed", "holdout", "bridge", "calibration"}:
        raise ValueError("Unknown comparison series")
    for key in ("provider", "model", "revision", "reasoning"):
        if label(plan["model"][key], key).lower() in {"unknown", "latest", "default"}:
            raise ValueError("Unpinned model configuration")
    for field in ("panel", "controller", "task", "verifier", "graph", "roles", "fixture",
                  "image", "sdk", "parent"):
        digest(plan["pins"][field])
    preparation(plan["preparation"])
    policy(plan["limits"])
    validate_access(plan["access"])
    inherited = {}
    roles = set()
    for path, item in plan["layout"].items():
        name = Path(label(path, "file name"))
        if name.is_absolute() or ".." in name.parts or name.as_posix() != path or path == ".":
            raise ValueError("Invalid participant file name")
        role, mode = item["role"], item["delivery"]
        if role not in INPUTS or mode not in MODES:
            raise ValueError(f"Unknown role or delivery for {path}")
        roles.add(role)
        if role == "prompt" and mode != "opening":
            raise ValueError("Deliver the registered prompt in the opening")
        # Inherited file names may change across chains. Uniform delivery for
        # each role keeps its exposure comparable independently of such edits.
        if role in {"starter", "lock"} and inherited.setdefault(role, mode) != mode:
            raise ValueError(f"Mixed delivery for inherited {role}")
    if not {"prompt", "starter"} <= roles:
        raise ValueError("Missing request or starter")


def validate_registration(manifest):
    """Recheck envelope contents before enrollment or contact accounting without loading private files."""
    if type(manifest["version"]) is not int or manifest["version"] != 1:
        raise ValueError("Unknown registration version")
    plan = manifest["plan"]
    validate_plan(plan)
    artifacts = manifest["artifacts"]
    if artifacts.keys() != plan["layout"].keys():
        raise ValueError("Incomplete registration inventory")
    for path, declared in plan["layout"].items():
        item = artifacts[path]
        if any(item[key] != declared[key] for key in ("role", "delivery")):
            raise ValueError(f"Inventory disagrees with layout for {path}")
        digest(item["sha256"])
        role = item["role"]
        required = role in GUIDANCE | {"prompt", "starter"}
        size = natural(item["bytes"], f"byte count for {path}", 1 if required else 0)
        if role in GUIDANCE:
            lines = natural(item["lines"], "lines", 1)
            sections = item["sections"]
            if (lines > size or not isinstance(sections, list)
                    or any(natural(n, "section", 1) > lines for n in sections)
                    or sections != sorted(set(sections))):
                raise ValueError(f"Invalid section inventory for {path}")


def freeze(plan, packet: Path):
    """Measure a private packet and freeze the validated registration before author dispatch."""
    manifest = dict(version=1, plan=deepcopy(plan), artifacts=describe(packet, plan["layout"]))
    validate_registration(manifest)
    return manifest


def treatment(manifest):
    """Identify a stage's condition independently of a maintainer's own inherited files."""
    plan = manifest["plan"]
    # A new parent is expected in each chain. Changed access, examples or model must
    # still split the results, even when the coordinator reused a condition name.
    config = {k: v for k, v in plan.items() if k not in {"lineage", "layout", "pins"}}
    config["pins"] = {k: v for k, v in plan["pins"].items() if k != "parent"}
    config["inputs"] = {k: v for k, v in manifest["artifacts"].items()
                        if v["role"] not in {"starter", "lock"}}
    config["inheritedDelivery"] = sorted({(v["role"], v["delivery"])
                                          for v in manifest["artifacts"].values()
                                          if v["role"] in {"starter", "lock"}})
    return fingerprint(config)


def admit(manifest, expected, packet, delivery):
    """Check actual launch observations against the externally retained registration digest."""
    if type(delivery.get("version")) is not int or delivery["version"] != 1:
        raise ValueError("Unknown delivery version")
    if fingerprint(manifest) != digest(expected):
        raise ValueError("Changed registration")
    plan = manifest["plan"]
    if fingerprint(freeze(plan, packet)) != expected:
        raise ValueError("Staged file drift")
    for field in ("model", "access", "layout", "pins", "limits"):
        if fingerprint(delivery[field]) != fingerprint(plan[field]):
            raise ValueError(f"Delivery mismatch in {field}")
    # An injected instruction can exist in staging without reaching the opening context.
    opening = {k: v["sha256"] for k, v in manifest["artifacts"].items() if v["delivery"] == "opening"}
    if delivery["opening"] != opening:
        raise ValueError("Missing or changed opening material")
    # The controller measures each runtime surface independently. On-demand
    # hashes prove availability only. They are not tool-use observations.
    observed = delivery.get("deliveredFiles")
    required = {mode: {} for mode in MODES - {"opening"}}
    for path, item in manifest["artifacts"].items():
        if item["delivery"] != "opening":
            required[item["delivery"]][path] = item["sha256"]
    if observed != required:
        raise ValueError("Missing, extra or changed runtime files")
    return expected


def exposure(registrations, *, complete):
    """Classify scored starts in dispatch order. An incomplete ledger cannot establish cold starts."""
    if type(complete) is not bool:
        raise ValueError("Specify whether the prior dispatch ledger is complete")
    seen = set()
    prior = {}
    rehearsals = {}
    for run, manifest in registrations:
        label(run, "run")
        validate_registration(manifest)
        if run in seen:
            raise ValueError("Repeated dispatch")
        seen.add(run)
        plan = manifest["plan"]
        model = plan["model"]
        generation = (model["provider"], model["model"], model["revision"])
        earlier = prior.setdefault(generation, [])
        unscored = rehearsals.setdefault(generation, [])
        same_arm = [r for r, arm in earlier if arm == plan["arm"]]
        same_calibrations = [r for r, arm in unscored if arm == plan["arm"]]
        scored = plan["series"] != "calibration"
        yield dict(run=run, scored=scored, generation=list(generation), prior=[r for r, _ in earlier],
                   priorScoredInArm=same_arm, priorCalibrations=[r for r, _ in unscored],
                   priorCalibrationsInArm=same_calibrations,
                   firstScored=(not earlier if scored and complete else None),
                   firstExposure=(not earlier and not unscored if scored and complete else None),
                   firstScoredInArm=(not same_arm if scored and complete else None),
                   firstExposureInArm=(not same_arm and not same_calibrations if scored and complete else None),
                   familiarityControl=plan["familiarityControl"],
                   guidance={k: v for k, v in manifest["artifacts"].items() if v["role"] in GUIDANCE})
        contacts = earlier if scored else unscored
        contacts.append((run, plan["arm"]))


def usage_report(limits, updates):
    """Replay cumulative thread counters across phases, retaining cache hits and any overrun."""
    meter = Meter(policy(limits), require_last=True)
    for event in updates:
        meter.update(event["total"], event["last"])
    return dict(usage=meter.usage, policy=meter.policy.name, **meter.summary())


def effort(plan, receipt):
    """Reconcile provider counters, build attempts, elapsed time and terminal limit separately."""
    if type(receipt.get("version")) is not int or receipt["version"] != 1:
        raise ValueError("Unknown effort receipt version")
    usage = usage_report(plan["limits"], receipt["usage"])
    elapsed = natural(receipt["elapsedMs"], "elapsed time")
    builds = receipt["builds"]
    access = plan["access"]
    if not isinstance(builds, list) or len(builds) > access["maxBuilds"]:
        raise ValueError("Exceeded build access")
    previous = 0
    for event in builds:
        when = natural(event["atMs"], "build time")
        if when < previous or when > elapsed or type(event["success"]) is not bool:
            raise ValueError("Invalid build observations")
        if event["mode"] not in {"compile", "exercise"} or (
                access["mode"] == "compile" and event["mode"] == "exercise"):
            raise ValueError("Unauthorized execution")
        if event["diagnostics"] != access["diagnostics"]:
            raise ValueError("Changed feedback")
        if event["diagnostics"] != "none":
            digest(event["visibleSha256"])
        previous = when
    stop = receipt["stop"]
    over_time = elapsed >= plan["limits"]["seconds"] * 1000
    over_tokens = usage["firstCrossing"] is not None
    if stop not in {"completed", "token-budget", "time-budget", "interrupted"}:
        raise ValueError("Unknown terminal status")
    if ((stop == "completed" and (over_time or over_tokens))
            or (stop == "time-budget" and not over_time) or (stop == "token-budget" and not over_tokens)):
        raise ValueError("Contradictory budget stop")
    return dict(stop=stop, elapsedMs=elapsed, costMicrosUSD=natural(receipt["costMicrosUSD"], "cost"),
                toolCalls=natural(receipt["toolCalls"], "tool calls"),
                feedbackAttempts=len(builds), buildSucceeded=builds[-1]["success"] if builds else None,
                firstPassingBuildMs=next((b["atMs"] for b in builds if b["success"]), None),
                **usage)
