"""Reconcile the matched durability comparisons from frozen sessions without new model calls."""
from hashlib import sha256
from statistics import mean, median
from zipfile import ZipFile

from cohesive_evals.harness.budget import Meter, token_update, token_updates
from cohesive_evals.evidence import dump, read_json, sha, trace_events
from matched_durability import (
    CONFIGURATIONS, RECOVERY_HOST, EFFICIENCY, EFFICIENCY_ARMS, FACTORIAL, TRUSTED, files, output_policy,
    ARMS, CONCURRENCY, DURABLE, EXAMPLE, POLICIES, POLICY, STORAGE, TEMPORAL_IMAGE, TEMPORAL_NET,
    concurrency_packet, observer_packet, packet, test_instructions,
)
from cohesive_evals.harness.activity import activity
from native_history import REPORT, archive, classify, compliance, recovery

OUTPUT = DURABLE / "matched-02"
PREVIEW = DURABLE / "concurrency-02"
REPEATS = DURABLE / "concurrency-03"
STACKS = {
    "cohesive": "Cohesive .NET",
    "conventional": "Conventional .NET",
    "conventional-typescript": "Temporal",
    "effect": "Effect",
    "alchemy": "Alchemy Domain",
}
SIX_STACKS = {
    **STACKS,
    "conventional": "Conventional .NET (Durable Task)",
    "conventional-typescript": "Temporal TypeScript",
    TEMPORAL_NET: "Temporal .NET",
}
EXTENDED = DURABLE / "concurrency-04"
PROVIDERS = {"claude": "Claude", "gpt": "GPT"}


def folder_for(arm, provider, turn):
    """Resolve each independent author turn once, excluding control replays and diagnostics."""
    if turn == 1:
        return archive(provider, arm)
    base = DURABLE / "effect-repeat-01" if arm == "effect" else OUTPUT / arm
    return base / f"{provider}{turn}"


def recovery_score(grade):
    """Count only complete ordered recovery schedules and preserve partial setup classifications."""
    kind = grade["kind"]
    cases = grade.get("cases", [])
    if kind not in ("passed", "behavior"):
        return dict(kind=kind, point=grade.get("point"), observed=len(cases))
    if [case["point"] for case in cases] != [*recovery.protocol.POINTS, "capacity"]:
        raise ValueError("Incomplete recovery schedule")
    if any(case["kind"] not in ("behavior", "passed") for case in cases):
        raise ValueError("Unexpected case classification")
    failures = [case["point"] for case in cases if case["kind"] == "behavior"]
    if bool(failures) != (kind == "behavior"):
        raise ValueError("Inconsistent recovery verdict")
    return dict(kind=kind, passed=len(cases) - len(failures), failures=failures)


def verify_repeat(dispatch, arm, provider):
    """Require the fixed Claude-era fixture and the controller versions from the Effect repeats."""
    expected = read_json(archive("claude", arm) / "dispatch.json")
    controller = read_json(folder_for("effect", provider, 2) / "dispatch.json")
    for key in ("controller", "model"):
        expected[key] = controller[key]
    if arm in ARMS and provider == "gpt":
        expected["execServerSha256"] = controller["execServerSha256"]
    if arm == "conventional":
        # Each invocation dumps a new blank database. Its archive includes the export time.
        expected["databaseSha256"] = dispatch["databaseSha256"]
    if dispatch != expected:
        changes = sorted(k for k in set(dispatch) | set(expected) if dispatch.get(k) != expected.get(k))
        raise ValueError(f"Unexpected {arm} {provider} dispatch changes: {changes}")


def budget_breakdown(path, meter):
    """Reconcile opening and later uncached input with the charge and count observed command outcomes."""
    opening, _ = next(token_updates(path))
    usage = meter.usage
    uncached = usage["inputTokens"] - usage["cachedInputTokens"]
    first = opening["inputTokens"] - opening["cachedInputTokens"]
    if uncached + usage["outputTokens"] != meter.charged or not 0 <= first <= uncached:
        raise ValueError(f"Unreconciled budget at {path}")
    commands = []
    for event in trace_events(path):
        if event["method"] == "item/completed":
            item = event["params"]["item"]
            if item["type"] == "commandExecution":
                commands.append(item.get("exitCode"))
    return dict(uncachedInput=uncached, openingInput=first, laterInput=uncached - first,
                output=usage["outputTokens"], commands=len(commands),
                nonzero=sum(code not in (None, 0) for code in commands))


def verified_meter(folder, session):
    """Reject provider failures and reconcile each frozen counter with the controller stream."""
    meter = Meter(POLICY)
    for update in token_updates(folder / "events.jsonl.gz"):
        meter.update(*update)
    if meter.summary() != session["budget"] or meter.usage != session["usage"]:
        raise ValueError(f"Usage mismatch at {folder}")
    if session["stop"] not in ("completed", "token-budget", "wall-budget"):
        raise ValueError(f"Provider failure at {folder}")
    return meter


def command_summary(path):
    """Group completed commands by observed activity, preserving unavailable lengths separately."""
    totals = {}
    for event in trace_events(path):
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] != "commandExecution":
            continue
        label = item["category"]
        size = item["outputBytes"]
        activity(label, size)
        group = totals.setdefault(label, dict(calls=0, outputBytes=0, missing=0, nonzero=0))
        group["calls"] += 1
        group["nonzero"] += int(item.get("exitCode") not in (0, None))
        if size is None:
            group["missing"] += 1
        else:
            group["outputBytes"] += size
    return totals


def verified_trial(folder, expected):
    """Verify one frozen author turn against its complete expected dispatch."""
    if read_json(folder / "dispatch.json") != expected:
        raise ValueError(f"Unmatched author fixture at {folder}")
    session = read_json(folder / "session.json")
    meter = verified_meter(folder, session)
    path = folder / "events.jsonl.gz"
    budget = budget_breakdown(path, meter)
    commands = command_summary(path)
    if sum(group["calls"] for group in commands.values()) != budget["commands"]:
        raise ValueError(f"Incomplete activity coverage at {folder}")
    history = read_json(folder / "native.json")
    if (history["dispatchSha256"] != sha(folder / "dispatch.json")
            or history["patchSha256"] != sha(folder / "submission.patch")
            or history["compliance"] != compliance(history)):
        raise ValueError(f"Wrong native evidence at {folder}")
    return dict(session=folder.name, traceSha256=sha(path), stop=session["stop"],
                seconds=session["elapsedSeconds"],
                charged=meter.charged, budget=budget, activity=commands,
                recovery=recovery_score(read_json(folder / "grade.json")),
                native=history["compliance"], suite=read_json(folder / "tests.json")["kind"])


def updated_source(source, release, pins, package_id):
    """Check the published package and update only its feed entry, guide and project pins."""
    package, = read_json(release / "dependency-manifest.json")["packages"]
    path = release / package["file"]
    if sha(path) != package["sha256"]:
        raise ValueError("Published package mismatch")
    result = source.copy()
    for prefix in ("packages/", "docs/"):
        old, = (name for name in result if name.startswith(prefix + package_id + "."))
        del result[old]
    result.update(read_json(pins / "source.json"))
    with ZipFile(path) as archive:
        result[f"docs/{path.stem}.md"] = sha256(archive.read("README.md")).hexdigest()
    return result


def example_comparison(*, policies=False):
    """Check all dispatches and distinct transcripts for the selected example experiment."""
    root = POLICIES if policies else EXAMPLE.parent
    turns = ("1", "2", "3") if policies else ("",)
    rows = []
    for provider in PROVIDERS:
        expected = read_json(folder_for("cohesive", provider, 2) / "dispatch.json")
        if policies:
            expected["source"] = updated_source(expected["source"], POLICIES, POLICIES, "Cohesive.Adapters.AspNet")
        for condition in ("guides", "example"):
            if condition == "example":
                for name in ("Program.cs", "Echo.csproj"):
                    expected["source"][f"{EXAMPLE.name}/{name}"] = sha(root / EXAMPLE.name / name)
            for turn in turns:
                folder = root / f"{condition}-{provider}{turn}"
                rows.append(verified_trial(folder, expected))
    if len({row["traceSha256"] for row in rows}) != len(rows):
        raise ValueError("Repeated author transcript")
    return rows


def policy_table(rows):
    """Report independent verdicts, token costs and per-condition medians across three turns."""
    lines = ["# Named policy trials", "", "Each configuration has three fresh turns. "
             "Medians are computed separately. See the [method and limitations](README.md).", "",
             "| Provider | Condition | Recovery | Native | Suite | Completed | Charged | Uncached input | Output | Calls | Seconds |",
             "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for provider, label in PROVIDERS.items():
        for condition in ("guides", "example"):
            group = [r for r in rows if r["session"].startswith(f"{condition}-{provider}")]
            if len(group) != 3:
                raise ValueError("Incomplete three-turn comparison")
            counts = [sum(r["recovery"]["kind"] == "passed" for r in group),
                      sum(r["native"] == "passed" for r in group),
                      sum(r["suite"] == "passed" for r in group),
                      sum(r["stop"] == "completed" for r in group)]
            values = [median(r["charged"] for r in group)]
            for key in ("uncachedInput", "output", "commands"):
                values.append(median(r["budget"][key] for r in group))
            values.append(round(median(r["seconds"] for r in group)))
            cells = [label, condition, *(f"{count}/3" for count in counts), *(f"{v:,}" for v in values)]
            lines.append("| " + " | ".join(cells) + " |")
    lines.extend(["", "## Individual observations", "",
                  "| Session | Recovery | Native | Suite | Stop | Charged | Uncached input | Output | Calls | Observed bytes | Missing lengths | Seconds |",
                  "| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"])
    for row in rows:
        name = row["session"]
        budget = row["budget"]
        activity_totals = row["activity"].values()
        size = sum(group["outputBytes"] for group in activity_totals)
        missing = sum(group["missing"] for group in activity_totals)
        grade = row["recovery"]
        score = f'{grade["passed"]}/11' if "passed" in grade else grade["kind"]
        lines.append(f'| [{name}]({name}) | [{score}]({name}/grade.json) | [{row["native"]}]({name}/native.json) '
                     f'| [{row["suite"]}]({name}/tests.json) | {row["stop"]} | {row["charged"]:,} '
                     f'| {budget["uncachedInput"]:,} | {budget["output"]:,} | {budget["commands"]} '
                     f'| {size:,} | {missing} | {row["seconds"]:.0f} |')
    return "\n".join(lines) + "\n"


def trial(arm, provider, turn):
    """Verify usage and evidence provenance, including the original corrected observer replay."""
    folder = folder_for(arm, provider, turn)
    dispatch = read_json(folder / "dispatch.json")
    session = read_json(folder / "session.json")
    patch = sha(folder / "submission.patch")
    if dispatch["arm"] != arm or dispatch["tokens"] != POLICY.limit or dispatch["tokenPolicy"] != POLICY.name:
        raise ValueError(f"Wrong condition or token policy at {folder}")
    if turn > 1:
        verify_repeat(dispatch, arm, provider)
    meter = verified_meter(folder, session)
    grade_path = folder / "grade.json"
    tests_path = folder / "tests.json"
    if turn == 1 and arm == "cohesive":
        grade_path = tests_path = DURABLE / "claude-01" / f"{provider}.json"
        replay = read_json(grade_path)
        if replay["patchSha256"] != patch:
            raise ValueError("Cohesive observer replay is for a different submission")
        grade, tests = replay["grade"], replay["tests"]
    else:
        grade, tests = read_json(grade_path), read_json(tests_path)
    history_path = REPORT / provider / f"{arm}.json" if turn == 1 else folder / "native.json"
    history = read_json(history_path)
    if history["patchSha256"] != patch or history["dispatchSha256"] != sha(folder / "dispatch.json"):
        raise ValueError(f"History provenance mismatch at {folder}")
    for case in history.get("cases", {}).values():
        if "runs" in case and (case["baseline"] or classify(case["runs"]) != case["kind"]):
            raise ValueError(f"Invalid activity classification at {folder}")
    verdict = compliance(history)
    if turn > 1 and history["compliance"] != verdict:
        raise ValueError(f"Invalid native verdict at {folder}")
    return dict(arm=arm, provider=provider, turn=turn, model=dispatch["model"], controller=dispatch["controller"],
                session=str(folder.relative_to(DURABLE)), patchSha256=patch, stop=session["stop"],
                charged=meter.charged, budget=budget_breakdown(folder / "events.jsonl.gz", meter),
                seconds=session["elapsedSeconds"], recovery=recovery_score(grade),
                native=verdict, historyKind=history["kind"], suite=tests["kind"],
                gradePath=str(grade_path.relative_to(DURABLE)), suitePath=str(tests_path.relative_to(DURABLE)),
                historyPath=str(history_path.relative_to(DURABLE)))


def matrix():
    """Require all thirty independent sessions before computing per-configuration counts."""
    rows = [trial(arm, provider, turn) for arm in STACKS for provider in PROVIDERS for turn in (1, 2, 3)]
    if len({sha(DURABLE / row["session"] / "events.jsonl.gz") for row in rows}) != len(rows):
        raise ValueError("Repeated author transcript")
    return rows


def table(rows):
    """Render per-turn links and counts, retaining explicit non-behavior outcomes."""
    lines = ["# Verified durability sessions", "",
             "Each row below summarizes three independent turns. Recovery requires all eleven cases. "
             "Native requires separate completed activities on both paths. Joint requires both. "
             "The submitted suite is scored separately. The [comparison notes](README.md) describe the controls.",
             "", "| Stack | Model | Recovery | Native | Joint | Suite | Median charged tokens |",
             "| --- | --- | ---: | ---: | ---: | ---: | ---: |"]
    for arm, stack in STACKS.items():
        for provider, model in PROVIDERS.items():
            group = [r for r in rows if (r["arm"], r["provider"]) == (arm, provider)]
            http = sum(r["recovery"]["kind"] == "passed" for r in group)
            native = sum(r["native"] == "passed" for r in group)
            joint = sum(r["recovery"]["kind"] == r["native"] == "passed" for r in group)
            suite = sum(r["suite"] == "passed" for r in group)
            tokens = median(r["charged"] for r in group)
            lines.append(f"| {stack} | {model} | {http}/3 | {native}/3 | {joint}/3 | {suite}/3 | {tokens:,} |")
    lines.extend(["", "## Budget breakdown", "",
                  "Medians of three turns per row. Opening and later input exclude cached tokens. "
                  "Each median is computed separately, so columns may not sum to the median charge. "
                  "Commands count recorded shell outcomes. Nonzero exits can include ordinary probes.", "",
                  "| Stack | Model | Uncached input | Opening | Later | Output | Commands | Nonzero |",
                  "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |"])
    for arm, stack in STACKS.items():
        for provider, model in PROVIDERS.items():
            group = [r["budget"] for r in rows if (r["arm"], r["provider"]) == (arm, provider)]
            fields = ("uncachedInput", "openingInput", "laterInput", "output", "commands", "nonzero")
            values = [f"{median(r[key] for r in group):,}" for key in fields]
            lines.append(f"| {stack} | {model} | " + " | ".join(values) + " |")
    lines.extend(["", "## Evidence by turn", "",
                  "| Stack | Session | Recovery | Native | Suite | Stop | Charged tokens |",
                  "| --- | --- | --- | --- | --- | --- | ---: |"])
    for row in rows:
        score = row["recovery"]
        label = f'{score["passed"]}/11' if "passed" in score else score["kind"]
        name = f'{PROVIDERS[row["provider"]]} {row["turn"]}'
        lines.append(f'| {STACKS[row["arm"]]} | [{name}](../{row["session"]}) | [{label}](../{row["gradePath"]}) '
                     f'| [{row["native"]}](../{row["historyPath"]}) | [{row["suite"]}](../{row["suitePath"]}) '
                     f'| {row["stop"]} | {row["charged"]:,} |')
    return "\n".join(lines) + "\n"


def concurrency_dispatch(arm, provider, folder):
    """Reconstruct the expected packet and input hashes from the preceding qualified turn."""
    if arm == TEMPORAL_NET:
        # Start from the exact C# packet and inputs, including the controller suffix.
        expected = concurrency_dispatch("conventional", provider, folder)
        expected.update(arm=arm, temporalImage=TEMPORAL_IMAGE)
        expected["packet"] = expected["packet"].replace(
            POLICY.prompt(concurrency_packet("conventional")), POLICY.prompt(concurrency_packet(arm))
        ).replace(test_instructions(), test_instructions(arm))
        reference = DURABLE / "reference" / arm
        source = {k: v for k, v in expected["source"].items() if not k.startswith("packages/")}
        source.update(read_json(reference / "packages.json"))
        for filename in ("Fulfillment.Application.csproj", "packages.lock.json"):
            overlay = filename + ".overlay" if filename.endswith(".csproj") else filename
            source["src/Fulfillment.Application/" + filename] = sha(reference / overlay)
        expected["source"] = source
        return expected
    baseline = POLICIES / f"example-{provider}1" if arm == "cohesive" else folder_for(arm, provider, 2)
    expected = read_json(baseline / "dispatch.json")
    previous = observer_packet() if arm == "cohesive" else packet(arm, legacy=True)
    old = POLICY.prompt(previous)
    if not expected["packet"].startswith(old):
        raise ValueError(f"Unexpected prior packet for {arm}")
    expected["packet"] = POLICY.prompt(concurrency_packet(arm)) + expected["packet"][len(old):]
    if arm == "cohesive":
        expected["source"] = updated_source(expected["source"], STORAGE, CONCURRENCY, "Cohesive.Storage")
    elif arm == "conventional":
        # Each new pg_dump embeds its export time. The live grader validates it against the staged seed.
        expected["databaseSha256"] = read_json(folder / "dispatch.json")["databaseSha256"]
    return expected


def contention_trial(arm, provider, folder, *, configuration="control"):
    """Verify one concurrent author submission against its exact dispatch and audit hashes."""
    expected = concurrency_dispatch(arm, provider, folder)
    if arm == "cohesive" and "recoveryHostSha256" in read_json(folder / "dispatch.json"):
        expected["recoveryHostSha256"] = sha(RECOVERY_HOST)
        grade = read_json(folder / "grade.json")
        if grade["kind"] in ("passed", "behavior") and grade.get("observer", {}).get(
                "tests/Fulfillment.TestHost/Program.cs") != sha(RECOVERY_HOST):
            raise ValueError("Incorrect recovery observer")
    factors = () if configuration in EFFICIENCY_ARMS else CONFIGURATIONS[configuration]
    if configuration in EFFICIENCY_ARMS:
        expected["source"] = updated_source(expected["source"], TRUSTED, TRUSTED, "Cohesive.Adapters.AspNet")
        if expected["source"] != read_json(TRUSTED / "smoke.json")["source"]:
            raise ValueError("Trusted dispatch differs from the tested fixture")
        if "compact" in EFFICIENCY_ARMS[configuration]:
            expected["source"] = {name: digest for name, digest in expected["source"].items()
                                  if not name.startswith("docs/")}
            expected["source"].update(files(EFFICIENCY / "inputs/compact"))
        if "bounded" in EFFICIENCY_ARMS[configuration]:
            expected["shellOutput"] = output_policy()
    for factor in factors:
        extra = files(FACTORIAL / "inputs" / factor)
        if arm != "cohesive" or not extra or extra.keys() & expected["source"].keys():
            raise ValueError(f"Invalid experimental input for {factor}")
        expected["source"].update(extra)
    row = verified_trial(folder, expected)
    if sha(folder / "database.dump") != read_json(folder / "checkpoint.json")["databaseSha256"]:
        raise ValueError(f"Final database archive mismatch at {folder}")
    patch = sha(folder / "submission.patch")
    for name in ("concurrency", "callers") if arm == "cohesive" else ("concurrency",):
        evidence = read_json(folder / f"{name}.json")
        if evidence["patchSha256"] != patch or evidence["dispatchSha256"] != sha(folder / "dispatch.json"):
            raise ValueError(f"Unmatched {name} evidence at {folder}")
        row[name] = evidence["kind"]
        if name == "concurrency":
            cases = evidence.get("cases", [])
            if evidence["kind"] in ("passed", "behavior"):
                if [c["initial"] for c in cases] != [12, 5]:
                    raise ValueError(f"Incomplete concurrency schedule at {folder}")
                passed = all(c["kind"] == "passed" for c in cases)
                if passed != (evidence["kind"] == "passed"):
                    raise ValueError(f"Inconsistent concurrency verdict at {folder}")
            row["inventory"] = [c.get("failure", c.get("kind", "setup")) for c in cases]
    row.update(arm=arm, model=expected["model"], patchSha256=patch)
    return row


def concurrency_trials():
    """Verify budget, dispatch, grade provenance and all ten distinct author turns."""
    rows = []
    for arm in STACKS:
        for provider in PROVIDERS:
            row = contention_trial(arm, provider, PREVIEW / arm / provider)
            row["session"] = f"{arm}/{provider}"
            rows.append(row)
    if len({row["traceSha256"] for row in rows}) != len(rows):
        raise ValueError("Repeated author transcript")
    return rows


def concurrency_table(rows):
    """Render links to the independent grades and keep unobserved cases explicit."""
    lines = ["# Concurrent admissions by author turn", "",
             "Each row links to one frozen submission. The [notes](README.md) describe the task and limits.", "",
             "| Stack | Author | Ample | Scarce | Recovery | Native | Suite | Callers | Stop | Charged tokens |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | ---: |"]
    for row in rows:
        path = row["session"]
        ample, scarce = (row["inventory"] + [row["concurrency"]] * 2)[:2]
        caller = f'[{row["callers"]}]({path}/callers.json)' if "callers" in row else "—"
        lines.append(f'| {STACKS[row["arm"]]} | [{row["model"]}]({path}/submission.patch) '
                     f'| [{ample}]({path}/concurrency.json) | [{scarce}]({path}/concurrency.json) '
                     f'| [{row["recovery"]["kind"]}]({path}/grade.json) | [{row["native"]}]({path}/native.json) '
                     f'| [{row["suite"]}]({path}/tests.json) | {caller} | {row["stop"]} | {row["charged"]:,} |')
    return "\n".join(lines) + "\n"


def budget_landmarks(path):
    """Report the last known charge before shell milestones, without attributing tokens to commands."""
    meter = Meter(POLICY)
    first = {}
    for event in trace_events(path):
        update = token_update(event)
        if update is not None:
            meter.update(*update)
        elif event["method"] == "item/completed":
            item = event["params"]["item"]
            if item["type"] == "commandExecution":
                first.setdefault(item["category"], meter.charged if meter.usage else 0)
    return first


def verified_effects(history, folder, row):
    """Validate the separately archived native audit and classify its scheduler records."""
    native = read_json(history)
    cases = native.get("cases", {})
    if (native["patchSha256"] != row["patchSha256"]
            or native["dispatchSha256"] != sha(folder / "dispatch.json")
            or native["compliance"] != compliance(native)
            or (cases and native.get("protocol") != "committed-effects-v2")):
        raise ValueError(f"Invalid committed effects audit at {history}")
    for case in cases.values():
        if "runs" in case and (case["baseline"] or classify(case["runs"]) != case["kind"]):
            raise ValueError(f"Invalid scheduler history at {history}")
    return native


def repeated_contention(*, extended=False):
    """Join first-turn replays and two new turns per pairing without changing the preview."""
    rows = []
    for arm in (SIX_STACKS if extended else STACKS):
        for provider in PROVIDERS:
            for turn in (1, 2, 3):
                if arm == TEMPORAL_NET:
                    folder = EXTENDED / arm / f"{provider}{turn}"
                    history = folder / "native.json"
                elif turn == 1:
                    folder = PREVIEW / arm / provider
                    history = REPEATS / arm / f"{provider}1.json"
                else:
                    folder = REPEATS / arm / f"{provider}{turn}"
                    history = folder / "native.json"
                row = contention_trial(arm, provider, folder)
                native = verified_effects(history, folder, row)
                cases = native.get("cases", {})
                row.update(provider=provider, turn=turn, session=str(folder.relative_to(DURABLE)),
                           nativePath=str(history.relative_to(DURABLE)), native=native["compliance"],
                           activityOnly=compliance(dict(cases=cases)),
                           firstCharge=budget_landmarks(folder / "events.jsonl.gz"))
                rows.append(row)
    if len({r["traceSha256"] for r in rows}) != len(rows):
        raise ValueError("Repeated transcript in contention comparison")
    return rows


def repeated_table(rows, *, extended=False):
    """Link each score to evidence and show pass counts for the same three submissions."""
    stacks = SIX_STACKS if extended else STACKS
    lines = [f"# Concurrent admissions across {len(rows)} turns", "",
             "Counts are passes out of three. Joint requires concurrency, recovery and native effects on "
             "the same turn. The submitted suite and Cohesive caller checks are separate. See the [notes](README.md).",
             "", "| Stack | Model | Concurrent | Recovery | Native effects | Joint | Suite | Median charged |",
             "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for arm, stack in stacks.items():
        for provider, model in PROVIDERS.items():
            group = [r for r in rows if (r["arm"], r["provider"]) == (arm, provider)]
            concurrent = sum(r["concurrency"] == "passed" for r in group)
            recovered = sum(r["recovery"]["kind"] == "passed" for r in group)
            native = sum(r["native"] == "passed" for r in group)
            joint = sum(r["recovery"]["kind"] == r["native"] == r["concurrency"] == "passed" for r in group)
            suite = sum(r["suite"] == "passed" for r in group)
            lines.append(f'| {stack} | {model} | {concurrent} | {recovered} | {native} | {joint} | {suite} '
                         f'| {median(r["charged"] for r in group):,} |')
    if extended:
        lines.extend(["", "## Token use", "",
                      "Means are per submission, rounded to whole tokens. Each stack has three turns per model. "
                      "Charged tokens include uncached input and output. The last usage update can exceed the limit.",
                      "", "| Stack | Claude mean | GPT mean | Mean input charged | Mean output | Mean charged | Cutoffs |",
                      "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"])
        for arm, stack in stacks.items():
            group = [r for r in rows if r["arm"] == arm]
            claude, gpt = [mean(r["charged"] for r in group if r["provider"] == provider)
                           for provider in ("claude", "gpt")]
            uncached = mean(r["budget"]["uncachedInput"] for r in group)
            output = mean(r["budget"]["output"] for r in group)
            cutoffs = sum(r["stop"] == "token-budget" for r in group)
            lines.append(f"| {stack} | {claude:,.0f} | {gpt:,.0f} | {uncached:,.0f} | {output:,.0f} "
                         f"| {uncached + output:,.0f} | {cutoffs}/{len(group)} |")
    lines.extend(["", "## Individual trials", "",
                  "| Stack | Author | Ample | Scarce | Recovery | Activity count | Native effects | Suite | Callers | Stop | Charged |",
                  "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | ---: |"])
    for row in rows:
        path = "../" + row["session"]
        ample, scarce = (row["inventory"] + [row["concurrency"]] * 2)[:2]
        caller = f'[{row["callers"]}]({path}/callers.json)' if "callers" in row else "—"
        lines.append(f'| {stacks[row["arm"]]} | [{PROVIDERS[row["provider"]]} {row["turn"]}]({path}/submission.patch) '
                     f'| [{ample}]({path}/concurrency.json) | [{scarce}]({path}/concurrency.json) '
                     f'| [{row["recovery"]["kind"]}]({path}/grade.json) | {row["activityOnly"]} '
                     f'| [{row["native"]}](../{row["nativePath"]}) | [{row["suite"]}]({path}/tests.json) '
                     f'| {caller} | {row["stop"]} | {row["charged"]:,} |')
    return "\n".join(lines) + "\n"


def factorial_trial(folder, configuration, provider, turn):
    """Verify one factor combination against the unchanged Cohesive packet and independent audits."""
    row = contention_trial("cohesive", provider, folder, configuration=configuration)
    verified_effects(folder / "native.json", folder, row)
    suite = read_json(folder / "tests.json")
    outcome = suite["kind"]
    if outcome == "build":
        outcome = "test build" if suite.get("phase") == "test-project" else "application build"
    elif outcome == "failed" and suite.get("output", "").strip() == "Recovery assertions have not been implemented.":
        outcome = "placeholder"
    row.update(configuration=configuration, provider=provider, turn=turn, suiteOutcome=outcome,
               session=f"{configuration}/{provider}{turn}")
    row["joint"] = row["recovery"]["kind"] == row["concurrency"] == row["native"] == "passed"
    row["independent"] = row["joint"] and row["callers"] == "passed"
    row["complete"] = row["independent"] and row["suite"] == "passed"
    return row


def factorial_trials():
    """Load all 24 new sessions and reject any repeated or reused author trace."""
    rows = []
    prior = {r["traceSha256"] for r in read_json(EXTENDED / "sessions.json")}
    for configuration in CONFIGURATIONS:
        for provider in PROVIDERS:
            for turn in (1, 2, 3):
                folder = FACTORIAL / configuration / f"{provider}{turn}"
                rows.append(factorial_trial(folder, configuration, provider, turn))
    traces = {r["traceSha256"] for r in rows}
    if len(traces) != len(rows) or traces & prior:
        raise ValueError("Repeated experimental transcript")
    return rows


def trusted_trials():
    """Verify the six new requests and compare with the existing discovery-only submissions."""
    prior = factorial_trials()
    rows = [dict(r, session="../concurrency-05/" + r["session"]) for r in prior if r["configuration"] == "discovery"]
    seen = {r["traceSha256"] for r in prior}
    for provider in PROVIDERS:
        for turn in (1, 2, 3):
            folder = TRUSTED / "trusted" / f"{provider}{turn}"
            row = factorial_trial(folder, "trusted", provider, turn)
            if row["traceSha256"] in seen:
                raise ValueError(f"Reused transcript at {folder}")
            seen.add(row["traceSha256"])
            rows.append(row)
    return rows


def efficiency_trials():
    """Verify all four new cells independently of the previous discovery and trusted runs."""
    prior = {r["traceSha256"] for root in (FACTORIAL, TRUSTED) for r in read_json(root / "sessions.json")}
    rows = []
    for configuration in EFFICIENCY_ARMS:
        for provider in PROVIDERS:
            for turn in (1, 2, 3):
                folder = EFFICIENCY / configuration / f"{provider}{turn}"
                row = factorial_trial(folder, configuration, provider, turn)
                if row["traceSha256"] in prior:
                    raise ValueError(f"Reused transcript at {folder}")
                prior.add(row["traceSha256"])
                rows.append(row)
    return rows


def factor_differences(rows, configurations):
    """Pool the two settings of the other factor in the balanced discovery experiment."""
    lines = []
    lines.extend(["", "## Average differences", "",
                  "Each row subtracts the 12 turns without the factor from the 12 with it. "
                  "Token columns compare means. Pass columns compare counts.", "",
                  "| Addition | Later input | Charged | Suite | Independent | Complete |",
                  "| --- | ---: | ---: | ---: | ---: | ---: |"])
    for factor in dict.fromkeys(key for keys in configurations.values() for key in keys):
        off, on = [[r for r in rows if (factor in configurations[r["configuration"]]) == enabled]
                   for enabled in (False, True)]
        later = mean(r["budget"]["laterInput"] for r in on) - mean(r["budget"]["laterInput"] for r in off)
        charged = mean(r["charged"] for r in on) - mean(r["charged"] for r in off)
        suite = sum(r["suite"] == "passed" for r in on) - sum(r["suite"] == "passed" for r in off)
        independent = sum(r["independent"] for r in on) - sum(r["independent"] for r in off)
        complete = sum(r["complete"] for r in on) - sum(r["complete"] for r in off)
        lines.append(f"| {factor} | {later:+,.0f} | {charged:+,.0f} | {suite:+} | {independent:+} | {complete:+} |")
    return lines


def factorial_table(rows, *, trusted=False, efficiency=False):
    """Show equal-sized cell means, marginal differences and links to every distinct grade."""
    title = "Trusted callers and recovery example" if trusted else "Cohesive discovery and recovery tests"
    if efficiency:
        title = "Compact SDK documentation and automatic output limits"
    lines = [f"# {title}", "",
             "See the [design and interpretation](README.md). Each configuration has three fresh turns per model. "
             "Durability requires recovery, concurrent inventory and native effects. Independent also requires callers. "
             "Complete also requires the participant suite.", "",
             "| Configuration | Model | Turns | Later input | Output | Charged | Cutoffs | Suite | Durability | Callers | Independent | Complete |",
             "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    configurations = ("discovery", "trusted") if trusted else CONFIGURATIONS
    if efficiency:
        configurations = EFFICIENCY_ARMS
    for configuration in configurations:
        for provider in (*PROVIDERS, "all"):
            group = [r for r in rows if r["configuration"] == configuration
                     and provider in ("all", r["provider"])]
            lines.append(f'| {configuration} | {PROVIDERS.get(provider, "Both")} | {len(group)} '
                         f'| {mean(r["budget"]["laterInput"] for r in group):,.0f} '
                         f'| {mean(r["budget"]["output"] for r in group):,.0f} '
                         f'| {mean(r["charged"] for r in group):,.0f} '
                         f'| {sum(r["stop"] == "token-budget" for r in group)} '
                         f'| {sum(r["suite"] == "passed" for r in group)} '
                         f'| {sum(r["joint"] for r in group)} | {sum(r["callers"] == "passed" for r in group)} '
                         f'| {sum(r["independent"] for r in group)} | {sum(r["complete"] for r in group)} |')
    if not trusted:
        lines.extend(factor_differences(rows, configurations))
    lines.extend(["", "## Individual trials", "",
                  "| Submission | Recovery | Concurrent | Native | Callers | Suite | Stop | Charged |",
                  "| --- | --- | --- | --- | --- | --- | --- | ---: |"])
    for row in rows:
        path = row["session"]
        label = path.removeprefix("../concurrency-05/")
        lines.append(f'| [{label}]({path}/submission.patch) | [{row["recovery"]["kind"]}]({path}/grade.json) '
                     f'| [{row["concurrency"]}]({path}/concurrency.json) | [{row["native"]}]({path}/native.json) '
                     f'| [{row["callers"]}]({path}/callers.json) | [{row["suiteOutcome"]}]({path}/tests.json) '
                     f'| [{row["stop"]}]({path}/session.json) | {row["charged"]:,} |')
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    rows = matrix()
    dump(OUTPUT / "sessions.json", rows)
    (OUTPUT / "results.md").write_text(table(rows))
    dump(EXAMPLE.parent / "sessions.json", example_comparison())
    trials = example_comparison(policies=True)
    dump(POLICIES / "sessions.json", trials)
    (POLICIES / "results.md").write_text(policy_table(trials))
    preview = concurrency_trials()
    dump(PREVIEW / "sessions.json", preview)
    (PREVIEW / "results.md").write_text(concurrency_table(preview))
    repeats = repeated_contention()
    dump(REPEATS / "sessions.json", repeats)
    (REPEATS / "results.md").write_text(repeated_table(repeats))
    expanded = repeated_contention(extended=True)
    dump(EXTENDED / "sessions.json", expanded)
    (EXTENDED / "results.md").write_text(repeated_table(expanded, extended=True))
    experiment = factorial_trials()
    dump(FACTORIAL / "sessions.json", experiment)
    (FACTORIAL / "results.md").write_text(factorial_table(experiment))
    trusted = trusted_trials()
    dump(TRUSTED / "sessions.json", trusted)
    (TRUSTED / "results.md").write_text(factorial_table(trusted, trusted=True))
    efficiency = efficiency_trials()
    dump(EFFICIENCY / "sessions.json", efficiency)
    (EFFICIENCY / "results.md").write_text(factorial_table(efficiency, efficiency=True))
