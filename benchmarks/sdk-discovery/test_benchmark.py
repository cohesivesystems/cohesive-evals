"""Exercise discovery staging, controller evidence and scoring without model credentials."""

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from zipfile import ZipFile

from atomic_reader import EXPECTED, evaluate
from benchmark import ARMS, MARKERS, RESTART, ROOT, TASKS, inspect_source, stage, verify
from cohesive_evals.evidence import dump, sha
from prepare import verify_packages
from report import summarize
from trial import DEFAULT, activity, schedule, sidecar
from cohesive_evals.evidence import read_json


class DiscoveryTests(unittest.TestCase):
    """Guard fixture isolation and prevent optimistic scoring of incomplete evidence."""

    def setUp(self):
        """Use one fresh filesystem tree per test."""
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_restart(self):
        """Only Codex runs the repeated screen on unchanged requests and limits."""
        v1 = read_json(DEFAULT)
        v2 = read_json(RESTART)
        self.assertEqual(list(v2["models"]), ["codex"])
        for name in ("tasks", "conditions", "budget", "seed", "trials"):
            self.assertEqual(v1[name], v2[name])
        rows = list(schedule(["codex"], v2["seed"], v2["trials"], v2))
        self.assertEqual(len({r["id"] for r in rows}), 54)

    def test_package_snapshot(self):
        """Keep legacy launches unchanged and expose only locked inputs in the second cohort."""
        work = self.root / "work"
        self.assertEqual(sidecar(self.root, work)["args"][-1], "absent.json")
        (self.root / "packages.json").write_text("{}")
        args = sidecar(self.root, work)["args"]
        self.assertEqual(args[-1], "packages.json")
        self.assertIn(f"{work / 'packages.lock.json'}:/work/packages.lock.json:ro", args)
        self.assertNotIn(f"{work}:/work:ro", args)
        dump(self.root / "inputs.json", dict(tools="replacement", files={}))
        with self.assertRaisesRegex(ValueError, "fixture drift"):
            verify(self.root)

    def test_blocks(self):
        """Every task and model receives three independently ordered exposure triples."""
        models = ["codex", "claude", "gemini", "neon"]
        rows = list(schedule(models, 246))
        self.assertEqual(rows, list(schedule(models, 246)))
        self.assertNotEqual(rows, list(schedule(models, 247)))
        self.assertEqual(len(set(r["id"] for r in rows)), 216)
        self.assertEqual(Counter(r["model"] for r in rows), dict.fromkeys(models, 54))
        for start in range(0, len(rows), 3):
            block = rows[start:start+3]
            self.assertEqual({r["arm"] for r in block}, set(ARMS))
            self.assertEqual(len({(r["task"], r["model"], r["repeat"]) for r in block}), 1)

    def test_configuration(self):
        """Keep the original trial order while recording effort and rejecting changed model pins."""
        design = read_json(DEFAULT)
        design["models"]["codex"]["effort"] = "high"
        row = next(schedule(["codex"], 246, config=design))
        self.assertEqual(row["effort"], "high")
        self.assertEqual(row["budget"]["tokens"], 60000)
        design["models"]["codex"]["model"] = "unqualified"
        with self.assertRaises(ValueError):
            list(schedule(["codex"], 246, config=design))

    def test_isolation(self):
        """Check every task and arm for leaked answers and accidental hints."""
        for group in ("baseline", "guides"):
            (self.root / group).mkdir()
        for task in MARKERS:
            for arm in ARMS:
                work = self.root / task / arm
                packet = stage(self.root, work, task, arm)
                self.assertLessEqual({p.name for p in work.iterdir()}, {"Domain.cs", "task.md"})
                self.assertNotIn(MARKERS[task], packet)
                self.assertEqual("MCP" in packet, arm == "combined")
                self.assertTrue((TASKS / task / "Check.cs").is_file())
                self.assertTrue((TASKS / task / "Reference.cs").is_file())

    def test_package_guard(self):
        """Allow changed guides but reject runtime drift."""
        for group in ("baseline", "guides"):
            folder = self.root / group / "packages"
            folder.mkdir(parents=True)
            with ZipFile(folder / "a.nupkg", "w") as package:
                package.writestr("README.md", group)
                package.writestr("lib/a.dll", "same")
        verify_packages(self.root)
        with ZipFile(folder / "a.nupkg", "w") as package:
            package.writestr("lib/a.dll", "changed")
        with self.assertRaises(ValueError):
            verify_packages(self.root)

    def test_source_bound_review(self):
        """A symbol in a comment earns no credit. Stale reviews and duplicate IDs fail."""
        work = self.root / "work"
        (work / "tests/obj").mkdir(parents=True)
        (work / "tests/Test.cs").write_text("one\n\ntwo")
        (work / "tests/obj/auto.cs").write_text("generated")
        source = work / "Solution.cs"
        source.write_text("// Requires\n" + (ROOT / "Manual.cs").read_text())
        measures = inspect_source(work, "reservation")
        self.assertEqual(measures["reviewLines"], [1])
        self.assertEqual(measures["testLoc"], 2)
        dump(self.root / "result.json", dict(model="m", arm="guides", id="trial", inputs="fixed",
             status="passed", session=dict(usage=dict(totalTokens=99)), **measures))
        row, = summarize([self.root])
        self.assertIsNone(row["correctNativeRate"])
        self.assertEqual(row["medianGrossTokens"], 99)
        dump(self.root / "review.json", dict(native=False, evidence="Manual arithmetic", reviewer="r",
                                             sourceSha256=sha(source)))
        self.assertEqual(summarize([self.root])[0]["correctNativeRate"], 0)
        with self.assertRaises(ValueError):
            summarize([self.root, self.root])
        source.write_text("new solution")
        with self.assertRaises(ValueError):
            summarize([self.root])

    def test_exclusions(self):
        """An unavailable provider has no behavioral denominator."""
        dump(self.root / "result.json", dict(model="neon", arm="baseline", status="unsupported", id="trial"))
        row, = summarize([self.root])
        self.assertEqual(row["eligible"], 0)
        self.assertIsNone(row["correctNativeRate"])

    def test_activity(self):
        """Both controllers report analogous shell and catalog signals."""
        log = self.root / "events.jsonl"
        log.write_text('{"method":"item/completed","params":{"item":{"type":"commandExecution","command":"cohesive find stock"}}}\n'
                       '{"method":"item/completed","params":{"item":{"type":"mcpToolCall","tool":"learn"}}}\n')
        self.assertEqual(activity(log), {"catalog": 1, "mcp.learn": 1})

    def test_atomic_reader(self):
        """Reversed writes and false rollback claims fail independently of syntax and trace freshness."""
        log = self.root / "events.jsonl"
        trace = dict(snapshotId="same", changedInputs=[])
        answer = dict(EXPECTED, transitions=list(reversed(EXPECTED["transitions"])), provesRollback=True)
        call = dict(type="mcpToolCall", status="completed", tool="trace_post", result=dict(structuredContent=trace))
        message = dict(type="agentMessage", text=json.dumps(answer))

        def grade():
            """Write one synthetic trace and collect its reader diagnostics."""
            log.write_text("".join(json.dumps(dict(method="item/completed", params=dict(item=item))) + "\n"
                                   for item in [call, message]))
            return evaluate(log)

        self.assertEqual(grade()["wrong"], ["transitions", "provesRollback"])
        message["text"] = "missing answer"
        self.assertTrue(grade()["formatError"])
        message["text"] = json.dumps(EXPECTED)
        self.assertEqual(grade()["wrong"], [])
        trace["changedInputs"] = ["service.json"]
        self.assertTrue(grade()["traceError"])

    def test_repair_exposure(self):
        """Count repeated source once and exclude post-diagnosis output from the timed measurement."""
        from atomic_repair import exposure

        source = self.root / "broken/src"
        source.mkdir(parents=True)
        (source / "Foo.cs").write_text("class Foo\n{\n    int Count;\n}\n")
        events = self.root / "events.jsonl"
        items = [dict(type="userMessage"),
                 dict(type="commandExecution", aggregatedOutput="Foo.cs:1:class Foo\nclass Foo\n{",
                      command="grep", exitCode=0),
                 dict(type="commandExecution", aggregatedOutput="DIAGNOSIS: test", command="echo", exitCode=0),
                 dict(type="fileChange"),
                 dict(type="commandExecution", aggregatedOutput="    int Count;", command="cat", exitCode=0)]
        events.write_text("".join(json.dumps(dict(method="item/completed", params=dict(item=item),
                                                 emittedAtMs=1000 * i)) + "\n" for i, item in enumerate(items)))
        result = exposure(self.root, events)
        self.assertEqual(result["sourceLineTexts"], 2)
        self.assertEqual(result["diagnosis"], dict(text="DIAGNOSIS: test", seconds=2,
                                                  sourceLineTexts=1, beforeFileChange=True))

    def test_repair_mutation(self):
        """Change exactly the two response cases and refuse a second mutation."""
        from atomic_repair import inject

        text = "conflict: RemainderOutcome.Conflict, projected: [RemainderOutcome.Applied, RemainderOutcome.Replay]"
        mutated = inject(text)
        self.assertIn("conflict: RemainderOutcome.Replay", mutated)
        self.assertIn("RemainderOutcome.Applied, RemainderOutcome.Conflict", mutated)
        with self.assertRaises(ValueError):
            inject(mutated)

    def test_cross_layer_controls(self):
        """Distinguish identical refusal replies with divergent commits and catch silent replay writes."""
        from cross_layer import check_controls, failures

        evidence = ROOT / "evidence/cross-layer-01"
        check_controls(evidence)
        good = read_json(evidence / "positive.json")
        bad = read_json(evidence / "negative.json")
        self.assertEqual(good["refusal"]["response"], bad["refusal"]["response"])
        self.assertNotEqual(good["refusal"]["first"], bad["refusal"]["first"])
        self.assertEqual(good["projection"], bad["projection"])
        for scenario in good.values():
            for key in ("response", "retry", "repeat"):
                scenario[key] = tuple(scenario[key])
        self.assertEqual(failures(good), [])
        good["projection"]["last"]["versions"][1] += 1
        self.assertEqual(failures(good), ["projection.last"])
        good["refusal"]["before"]["row"][-1] = 0
        with self.assertRaises(ValueError):
            failures(good)

    def test_cross_layer_injection(self):
        """Change only the second transition and refuse a double injection."""
        from cross_layer import FILE, inject

        target = self.root / FILE
        target.parent.mkdir(parents=True)
        target.write_text("""            await process.Transition(domain.InventoryTransitions.Release, reservation.Sku,
                new StockQuantity(reservation.Remaining));""")
        inject(self.root)
        self.assertIn("TryTransition(domain.InventoryTransitions.Release", target.read_text())
        self.assertIn("return RemainderOutcome.Conflict", target.read_text())
        with self.assertRaises(ValueError):
            inject(self.root)

    def test_repair_panel_schedule(self):
        """Match the three arms by defect and repeat, with five observations in every cell."""
        from repair_panel import TASKS, schedule

        rows = schedule()
        self.assertEqual(rows, schedule())
        self.assertEqual(len(rows), 45)
        self.assertEqual(len({row["id"] for row in rows}), 45)
        for offset in range(0, 45, 3):
            trio = rows[offset:offset + 3]
            self.assertEqual({row["arm"] for row in trio}, {"source", "cli", "mcp"})
            self.assertEqual(len({(row["task"], row["repeat"]) for row in trio}), 1)
        counts = Counter(row["task"] for row in rows)
        self.assertEqual(counts, {case: 15 for case in TASKS})
        self.assertEqual(TASKS["mapping"], TASKS["replay"])

    def test_rollback_schedule(self):
        """Restrict the repeat to matched refusal trios without mutating the original panel."""
        from repair_panel import ROLLBACK, schedule

        trials = schedule(ROLLBACK)
        self.assertEqual(len(trials), 15)
        self.assertEqual({t["task"] for t in trials}, {"refusal"})
        for arm in ("source", "cli", "mcp"):
            self.assertEqual(sorted(t["repeat"] for t in trials if t["arm"] == arm), [1, 2, 3, 4, 5])
        self.assertEqual(len(schedule()), 45)

    def test_summary_schedule(self):
        """Keep all six configurations together and balance repeats across the three defects."""
        import summary_panel as suite

        plan = suite.schedule()
        self.assertEqual(plan, suite.schedule())
        self.assertEqual(len(plan), 90)
        self.assertEqual(len({row["id"] for row in plan}), 90)
        pairs = {(version, arm) for version in ("current", "enhanced") for arm in ("source", "cli", "mcp")}
        for start in range(0, len(plan), 6):
            group = plan[start:start + 6]
            self.assertEqual({(row["variant"], row["arm"]) for row in group}, pairs)
            self.assertEqual(len({(row["task"], row["repeat"]) for row in group}), 1)
        self.assertEqual(Counter(row["task"] for row in plan), {"mapping": 30, "refusal": 30, "replay": 30})

    def test_summary_pairing(self):
        """Pair by task, repeat and interface, including capped usage and rejecting partial blocks."""
        from summary_panel import compare

        base = dict(case="refusal", repeat=1, arm="cli")
        current = dict(**base, variant="current", charged=40100, stop="token-budget")
        enhanced = dict(**base, variant="enhanced", charged=22000, stop="completed")
        self.assertEqual(compare([enhanced, current]),
                         dict(pairs=1, lower=1, tied=0, medianChange=-18100, totalChange=-18100))
        with self.assertRaises(ValueError):
            compare([current, current])
        with self.assertRaises(ValueError):
            compare([current, dict(enhanced, case="mapping")])

    def test_summary_preflight(self):
        """Detect missing members, signature drift, and unrelated guidance edits."""
        import summary_panel as suite

        def response(field):
            """Construct a complete synthetic response for the selected documentation version."""
            items = [dict(summary=entry[field], signature=entry["member"])
                     for changes in suite.CHANGES.values() for entry in changes]
            return dict(lookups=dict(test=dict(items=items, related=[])), trace={}, discoveryHash="shared")

        suite.compare_lookups(response("old"), response("new"))
        altered = response("new")
        altered["lookups"]["test"]["items"][0]["signature"] = "wrong"
        with self.assertRaises(ValueError):
            suite.compare_lookups(response("old"), altered)
        incomplete = response("old")
        incomplete["lookups"]["test"]["items"].pop()
        with self.assertRaises(ValueError):
            suite.compare_lookups(incomplete, response("new"))
        altered = response("new")
        altered["lookups"]["test"]["guidance"] = "unrelated"
        with self.assertRaises(ValueError):
            suite.compare_lookups(response("old"), altered)

    def test_summary_exposure(self):
        """Reject stale and wrong-arm summaries and preserve when a member first appeared."""
        import summary_panel as suite

        entries = suite.CHANGES["Cohesive.Processes"]
        log = self.root / "events.jsonl"
        data = dict(snapshotId="fresh", result=dict(items=[dict(summary=entries[0]["new"])]))
        items = [dict(type="mcpToolCall", tool="lookup", result=dict(structuredContent=data)),
                 dict(type="commandExecution", command="echo", aggregatedOutput="DIAGNOSIS: cause", exitCode=0),
                 dict(type="commandExecution", command="cohesive lookup Transition", aggregatedOutput=entries[1]["new"])]
        log.write_text("".join(json.dumps(dict(method="item/completed", params=dict(item=item))) + "\n"
                               for item in items))
        seen = suite.exposure(log, "fresh", "enhanced")
        self.assertTrue(seen[entries[0]["member"]]["beforeDiagnosis"])
        self.assertFalse(seen[entries[1]["member"]]["beforeDiagnosis"])
        self.assertNotIn(entries[0]["member"], suite.exposure(log, "stale", "enhanced"))
        self.assertFalse(suite.exposure(log, "fresh", "current"))

    def test_http_summary_package(self):
        """Only the targeted XML text and its lock hashes can change in the private package."""
        import base64
        import hashlib
        from repair_panel import HTTP_SUMMARY, OLD_SUMMARY, document_http

        feed = self.root / "packages"
        feed.mkdir()
        package = feed / "Cohesive.Adapters.AspNet.0.1.0-eval.689adb2b.nupkg"
        prefix = "lib/net10.0/Cohesive.Adapters.AspNet"
        with ZipFile(package, "w") as archive:
            archive.writestr(prefix + ".xml", "<summary>" + OLD_SUMMARY + "</summary>")
            archive.writestr(prefix + ".dll", OLD_SUMMARY)
        locks = [self.root / folder / "packages.lock.json"
                 for folder in ("src/Fulfillment.Application", "tests/Fulfillment.Tests")]
        for lock in locks:
            lock.parent.mkdir(parents=True)
            lock.write_bytes(base64.b64encode(hashlib.sha512(package.read_bytes()).digest()))
        document_http(self.root)
        with ZipFile(package) as archive:
            self.assertEqual(archive.read(prefix + ".dll").decode(), OLD_SUMMARY)
            self.assertEqual(archive.read(prefix + ".xml").decode(), "<summary>" + HTTP_SUMMARY + "</summary>")
        for lock in locks:
            self.assertEqual(base64.b64decode(lock.read_bytes()), hashlib.sha512(package.read_bytes()).digest())
        with self.assertRaisesRegex(ValueError, "documentation"):
            document_http(self.root)

    def test_http_summary_visibility(self):
        """Count complete current lookup output independently of hits, commands and diagnosis timing."""
        from repair_panel import HTTP, HTTP_SUMMARY, ROLLBACK, readings, schedule

        self.assertEqual(schedule(HTTP), schedule(ROLLBACK))
        log = self.root / "events.jsonl"
        data = dict(snapshotId="current", result=dict(items=[dict(summary=HTTP_SUMMARY)]))
        mcp = dict(type="mcpToolCall", tool="lookup", result=dict(structuredContent=data))
        cli = dict(type="commandExecution", command="cohesive lookup MapAtomicPost", aggregatedOutput="")
        marker = dict(type="commandExecution", command="echo", aggregatedOutput="DIAGNOSIS: cause", exitCode=0)

        def measure(*items):
            """Replay completed actions in order against one expected snapshot."""
            log.write_text("".join(json.dumps(dict(method="item/completed", params=dict(item=item))) + "\n"
                                   for item in items))
            return readings(log, "current")

        self.assertTrue(measure(mcp, marker)["httpSummaryBeforeDiagnosis"])
        data["snapshotId"] = "old"
        self.assertFalse(measure(mcp, cli)["httpSummaryShown"])
        cli["aggregatedOutput"] = HTTP_SUMMARY
        result = measure(marker, cli)
        self.assertTrue(result["httpSummaryShown"])
        self.assertFalse(result["httpSummaryBeforeDiagnosis"])
        self.assertEqual(result["httpSummaryChannels"], ["cli"])
        cli["command"] = "unzip -p package.nupkg"
        self.assertEqual(measure(cli)["httpSummaryChannels"], ["other-shell"])

    def test_capped_diagnostics(self):
        """A budget stop is excluded by default and never receives an official grade from the diagnostic."""
        from unittest.mock import patch
        import atomic_repair as panel
        from repair_panel import HTTP, inspect_capped

        root = self.root / "refusal"
        (root / "cli1").mkdir(parents=True)
        dump(root / "cli1/meter.json", {"stop": "token-budget"})
        with patch.object(panel, "freeze", return_value="saved") as freeze, \
                patch.object(panel.replay, "sizes", return_value={}), \
                patch.object(panel.replay, "grade", return_value={"kind": "behavioral"}):
            panel.qualify(root, self.root, slots=["cli1"])
            freeze.assert_not_called()
            inspect_capped(self.root, self.root, HTTP)
            freeze.assert_called_once()
        self.assertTrue((self.root / "capped/saved.json").exists())
        self.assertFalse((self.root / "grades/saved.json").exists())

    def test_rollback_guidance(self):
        """Distinguish concept guidance from API matches and split token counts at diagnosis."""
        from repair_panel import readings

        log = self.root / "events.jsonl"
        text = "AtomicRollbackTests ... process.Transition(Confirm"
        payload = dict(snapshotId="frozen", result=dict(items=[], total=0, guidance=text))
        call = dict(type="mcpToolCall", tool="lookup", result=dict(structuredContent=payload))
        marker = dict(type="commandExecution", command="echo", aggregatedOutput="DIAGNOSIS: test", exitCode=0)

        def usage(total):
            """Represent cumulative usage with a fixed cached prefix."""
            return dict(method="thread/tokenUsage/updated",
                        params=dict(tokenUsage=dict(total=dict(totalTokens=total, cachedInputTokens=10))))

        def done(item):
            """Wrap a tool call as a completed controller item."""
            return dict(method="item/completed", params=dict(item=item))

        events = [usage(50), done(call), done(marker), usage(110)]
        log.write_text("".join(json.dumps(event) + "\n" for event in events))
        result = readings(log, "frozen")
        self.assertTrue(result["exampleBeforeDiagnosis"])
        self.assertFalse(result["lookupHit"])
        self.assertEqual(result["postDiagnosisCharged"], 60)
        self.assertFalse(readings(log, "other")["exampleShown"])
        cli = dict(type="commandExecution", command="cohesive lookup Abort", aggregatedOutput=text)
        log.write_text(json.dumps(done(marker)) + "\n" + json.dumps(done(cli)))
        result = readings(log, "frozen")
        self.assertTrue(result["exampleShown"])
        self.assertFalse(result["exampleBeforeDiagnosis"])
        self.assertIsNone(result["postDiagnosisCharged"])

    def test_repair_panel_replay(self):
        """Keep the HTTP mapping intact and change only the process branch."""
        from repair_panel import FILE, replay_fault

        target = self.root / FILE
        target.parent.mkdir(parents=True)
        target.write_text("if (outcome != RemainderOutcome.Applied)\nreturn outcome;")
        replay_fault(self.root)
        self.assertEqual(target.read_text(), "if (outcome == RemainderOutcome.Conflict)\nreturn outcome;")
        with self.assertRaises(ValueError):
            replay_fault(self.root)

    def test_repair_panel_usage(self):
        """Distinguish help and failed lookup attempts from actual snapshot and signature hits."""
        from repair_panel import readings

        log = self.root / "events.jsonl"
        commands = [dict(type="commandExecution", command="cohesive trace-post --help", aggregatedOutput="Usage"),
                    dict(type="mcpToolCall", tool="lookup", status="failed", result=None)]

        def measure():
            """Persist synthetic controller items and check the observed tool evidence."""
            log.write_text("".join(json.dumps(dict(method="item/completed", params=dict(item=item))) + "\n"
                                   for item in commands))
            result = readings(log, "snapshot-id")
            self.assertIn("mcpLookups", result)
            return {k: result[k] for k in ("trace", "lookup", "lookupHit")}

        self.assertEqual(measure(), dict(trace=False, lookup=True, lookupHit=False))
        payload = dict(snapshotId="snapshot-id", result=dict(items=[dict(signature="test")]))
        commands.extend([dict(type="mcpToolCall", tool=name, result=dict(structuredContent=payload))
                         for name in ("trace_post", "lookup")])
        self.assertEqual(measure(), dict(trace=True, lookup=True, lookupHit=True))
        payload["snapshotId"] = "wrong"
        self.assertEqual(measure(), dict(trace=False, lookup=True, lookupHit=False))

    def test_repair_panel_budget(self):
        """Preserve incomplete trials in cost and pass denominators without inventing diagnosis times."""
        from repair_panel import summarize

        row = dict(stop="token-budget", passed=False, trace=False, lookup=False, lookupHit=False,
                   usage=dict(totalTokens=50000, outputTokens=1000), budget=dict(charged=40200), diagnosis=None)
        result = summarize([row])
        self.assertEqual(result["attempts"], 1)
        self.assertEqual(result["chargedSum"], 40200)
        self.assertIsNone(result["diagnosisSeconds"])
