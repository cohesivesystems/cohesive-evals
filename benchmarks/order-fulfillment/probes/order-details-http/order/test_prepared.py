"""Replay native evidence offline and optionally exercise a disposable Linux launch."""

import os
import runpy
import unittest
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import (
    basket,
    basket_latency,
    basket_tail,
    basket_variability,
    bursts,
    delivery,
    dispatch,
    load,
    matrix,
    pagination,
    profiles,
    rotation,
    scheduler,
    sibling_indexes,
    tails,
    update_tail,
    writes,
)
from cohesive_evals.order_details.build import ASP_NET, CORE, Builder
from cohesive_evals.order_details.experiments import (
    COLLATIONS,
    CONTEXT_BUILDS,
    PROVIDER,
    REGISTRY,
    Comparison,
    concurrent_studies,
)
from cohesive_evals.order_details.fixture import APP, BIN, Database, expanded_counts
from cohesive_evals.order_details.placement import IMAGE, Linux, check_route, runner
from cohesive_evals.order_details.prepared import (
    SERVER_VERSION,
    check_hosts,
    checked_hosts,
    partition_scans,
    report,
)
from cohesive_evals.order_details.sampling import BATCH, WARM, schedule
from cohesive_evals.order_details.timing import decode
from cohesive_evals.paired import TRIALS

DISPATCH = {s.name: s for s in profiles.DISPATCH}
HERE = Path(__file__).resolve().parent
PROFILES = profiles.Profiles(Builder(HERE.parent, HERE.parents[2] / "conditions"))
PARTITION = HERE.parent / "partition"
FIXED = HERE.parent / "fixed-cost/native"
BINDING = HERE.parent / "parameters"
EXECUTION = HERE.parent / "npgsql"


class PreparedChecks(unittest.TestCase):
    """Use synthetic counters to test acceptance and rejection independently of timing."""

    def setUp(self):
        """Model one prepared lookup per timed request on a pinned fixture."""
        self.study = REGISTRY["order"].study
        self.calls = BATCH * sum(
            label == "direct" for label, _ in schedule(PROVIDER, self.study.keys)
        )
        self.before = {
            "server": f"PostgreSQL {SERVER_VERSION} on test",
            "sql": (
                'SELECT o.id FROM "public"."cohesive_orders" o '
                "JOIN cohesive_reservations r ON r.order_id=o.id "
                "JOIN cohesive_inventory i ON i.sku=r.sku "
                "WHERE o.id=$1 AND o.partition_key=$2 AND $3 AND $4"
            ),
            "types": "text,text,boolean,boolean",
            "custom": 5,
            "generic": WARM - 5,
        }
        tables = [
            "public.cohesive_inventory",
            "public.cohesive_orders",
            "public.cohesive_reservations",
        ]
        self.before.update(
            sources=tables,
            mapped=tables,
            statementSha256=sha256(self.before["sql"].encode()).hexdigest(),
        )
        self.after = dict(self.before, generic=self.before["generic"] + self.calls)
        self.data = {
            "engine": "native",
            "hosts": {
                "direct": {
                    "version": "sha256:" + "a" * 64,
                    "before": self.before,
                    "after": self.after,
                }
            },
        }

    def test_custom_and_generic_plans_both_count(self):
        """A prepared statement may receive a mix of custom and generic plans."""
        self.after["custom"] += 1
        self.after["generic"] -= 1
        host = checked_hosts(self.data, self.study)["direct"]
        self.assertEqual(host["lookup"]["sql"], self.before["sql"])

    def test_lookup_bindings(self):
        """Stable counters cannot legitimize another table or a different binding layout."""
        for field, changed in (
            ("sources", ["other.cohesive_orders"]),
            ("mapped", ["public.unrelated"]),
            ("statementSha256", None),
            ("types", "text,text"),
            ("types", "uuid,text,boolean,boolean"),
            ("types", None),
            ("sql", "SELECT id FROM another_table WHERE id=$1"),
        ):
            with self.subTest(field=field, value=changed):
                original = self.before[field]
                for snapshot in (self.before, self.after):
                    snapshot[field] = changed
                with self.assertRaises(ValueError):
                    checked_hosts(self.data, self.study)
                for snapshot in (self.before, self.after):
                    snapshot[field] = original

    def test_reader_order_does_not_select_the_lookup_contract(self):
        """Verify a CTE using recorded metadata with the candidate scheduled first."""
        study = replace(self.study, labels=tuple(reversed(self.study.labels)))
        sql = "WITH result AS (" + self.before["sql"] + ") SELECT * FROM result"
        for snapshot in (self.before, self.after):
            snapshot.update(sql=sql, statementSha256=sha256(sql.encode()).hexdigest())
        self.assertEqual(
            checked_hosts(self.data, study)["direct"]["lookup"]["sql"], sql
        )
        with self.assertRaisesRegex(ValueError, "Lookup labels"):
            replace(study, lookups={"direct": study.lookups["direct"]})

    def test_server_sources_without_sdk_mapping(self):
        """The conventional reader uses only the physical plan and a single text binding."""
        host = self.data["hosts"].pop("direct")
        self.data["hosts"]["conventional"] = host
        sql = "SELECT * FROM orders JOIN reservations USING(id) JOIN inventory USING(id) WHERE id=$1"
        for snapshot in (self.before, self.after):
            snapshot.update(
                sql=sql,
                statementSha256=sha256(sql.encode()).hexdigest(),
                sources=["public.inventory", "public.orders", "public.reservations"],
                mapped=None,
                types="text",
            )
        self.assertIn("conventional", checked_hosts(self.data, self.study))
        self.before["types"] = self.after["types"] = "text,text"
        with self.assertRaisesRegex(ValueError, "parameter types"):
            checked_hosts(self.data, self.study)

    def test_archive_cannot_substitute_another_statement(self):
        """A protocol capture has no server plan metadata and must match its reviewed SQL."""
        data = {
            "engine": "pglite",
            "hosts": {"direct": {"initial": {"statements": ["SELECT 1"]}}},
        }
        with self.assertRaisesRegex(ValueError, "archived lookup"):
            checked_hosts(data, REGISTRY["archive-hot"].study)

    def test_counter_drift_and_query_changes_fail(self):
        """Do not accept an unmatched count, changed query or changed parameter types."""
        for field, replacement in (
            ("generic", self.after["generic"] - 1),
            ("custom", 6),
            ("sql", "SELECT 1"),
            ("types", "text"),
        ):
            with self.subTest(field=field):
                self.data["hosts"]["direct"]["after"] = {
                    **self.after,
                    field: replacement,
                }
                with self.assertRaises(ValueError):
                    checked_hosts(self.data, self.study)

    def test_native_requires_session_evidence(self):
        """A missing snapshot or embedded engine cannot establish native execution."""
        self.before["server"] = self.after["server"] = "PostgreSQL 19.0 (PGlite 0.6.3)"
        with self.assertRaisesRegex(ValueError, "native server"):
            checked_hosts(self.data, self.study)
        del self.data["hosts"]["direct"]["after"]
        with self.assertRaisesRegex(ValueError, "Missing"):
            checked_hosts(self.data, self.study)


class ArchivedComparison(unittest.TestCase):
    """Check the saved native run against the independent PGlite protocol capture."""

    def check_native_comparisons(self, root, treatment):
        """Replay both SDK comparisons against the prior protocol, fixture and boundary evidence."""
        protocol = read_json(HERE / "validation/first/prepared.json")["hosts"]
        reference = read_json(HERE / "native/first/prepared.json")["hosts"]
        boundaries = read_json(HERE / "native/boundaries/checked.json")["observations"]
        for name in ("order", treatment):
            out = root / name
            with self.subTest(comparison=name):
                self.assertEqual(read_json(out / "sdk.json")["experiment"], name)
                self.assertEqual(report(out), read_json(out / "summary.json"))
                self.assertEqual(
                    read_json(out / "boundaries/checked.json")["observations"],
                    boundaries,
                )
                for trial in TRIALS:
                    data = read_json(out / trial / "prepared.json")
                    self.assertEqual(data["engine"], "native")
                    for label, host in data["hosts"].items():
                        control = (
                            "conventional" if label == "conventional" else "direct"
                        )
                        self.assertEqual(host["version"], reference[control]["version"])
                        self.assertEqual(host["seed"], reference[control]["seed"])
                        lookup = host["before"]
                        if label in ("inline", "pooled", "session"):
                            self.assertEqual(lookup["types"], "text,text")
                            self.assertIn('"partition_key" = $2', lookup["sql"])
                            self.assertIn('"order_id" = $1', lookup["sql"])
                            self.assertEqual(lookup["sql"].count("LEFT JOIN"), 2)
                            self.assertNotIn("$3", lookup["sql"])
                            self.assertNotIn("FROM (", lookup["sql"])
                            self.assertTrue(lookup["sql"].endswith("LIMIT 2147483647"))
                            self.assertEqual(host["after"]["custom"], lookup["custom"])
                            continue
                        if (
                            name in ("buffered", "binding", "execution")
                            and label != "conventional"
                        ):
                            baseline = (
                                HERE.parent
                                / "column/equality"
                                / trial
                                / "prepared.json"
                            )
                            self.assertEqual(
                                lookup["sql"],
                                read_json(baseline)["hosts"]["column_equality"][
                                    "before"
                                ]["sql"],
                            )
                        elif label == "column_equality":
                            self.assertIn(" = $1)", lookup["sql"])
                            self.assertIn(" = $2)", lookup["sql"])
                            self.assertNotIn("$2 COLLATE", lookup["sql"])
                        else:
                            self.assertEqual(
                                [lookup["sql"]],
                                protocol[control]["initial"]["statements"],
                            )
                        self.assertEqual(
                            lookup["types"], protocol[control]["before"]["types"]
                        )
                        self.assertEqual(host["after"]["custom"], lookup["custom"])

        # Pin observations only for this evidence. Fresh runs may choose other plans.
        study = REGISTRY[treatment].study
        _, control, candidate = study.labels
        for trial in TRIALS:
            plans = read_json(root / treatment / trial / "plans.json")
            scans = partition_scans(plans, study.lookups)
            if treatment in ("buffered", "binding", "execution", "session"):
                self.assertEqual(
                    scans[control]["Index Cond"], scans[candidate]["Index Cond"]
                )
                self.assertEqual(scans[control]["Index Name"], "cohesive_orders_pkey")
            else:
                self.assertEqual(scans[control]["Node Type"], "Seq Scan")
            self.assertEqual(scans[candidate]["Index Name"], "cohesive_orders_pkey")
            for column in ("partition_key", "order_id"):
                self.assertIn(column, scans[candidate]["Index Cond"])

    @unittest.skipUnless(
        os.environ.get("ORDER_DETAILS_PREPARED"),
        "Requires a --queued workspace and Docker",
    )
    def test_dispatch_launches_instrumented_copy(self):
        """Run real services and verify observed DLLs, timing payloads and unchanged controls."""
        prepared = Path(os.environ["ORDER_DETAILS_PREPARED"]).resolve()
        study = DISPATCH["profile"]
        study = replace(study, workload=replace(study.workload, count=512, rounds=3))
        controls = {
            label: prepared / "conditions" / label / BIN / profiles.APP
            for label in ("conventional", "leased")
        }
        before = {label: sha(path) for label, path in controls.items()}
        with TemporaryDirectory() as scratch:
            work = Path(scratch)
            PROFILES.compare(work, [study], prepared)
            folder = work / study.name
            built = {
                label: sha(folder / "conditions" / label / BIN / profiles.APP)
                for label in study.labels
            }
            for label, path in controls.items():
                self.assertEqual(before[label], sha(path))
                self.assertNotEqual(before[label], built[label])
            self.assertEqual(built["leased"], built["threadpool"])
            for trial in load.read_trials(folder / "results").values():
                self.assertEqual(
                    built,
                    {
                        name: host["binaries"][profiles.APP]
                        for name, host in trial["hosts"].items()
                    },
                )
                for batch in trial["observations"]:
                    self.assertEqual(study.load.count, len(batch["stages"]))
                    self.assertGreater(
                        decode(dispatch.Stage, batch["stages"][0]).service, 0
                    )
                    self.assertIsInstance(batch["stages"][0], dict)

    def test_concurrent_recipe(self):
        """Keep candidate and load independent of label order and intervention."""
        study = DISPATCH["profile"]
        reordered = replace(
            study, labels=("threadpool", "leased", "conventional"), intervention=None
        )
        self.assertEqual(study.candidate, reordered.candidate)
        self.assertCountEqual(study.load.sessions, reordered.load.sessions)
        changed = replace(study, labels=(*study.labels, "other"))
        self.assertEqual(("leased", "threadpool", "other"), changed.load.sessions)
        clean = replace(study, timing=profiles.Timing.NONE)
        self.assertNotIn("dispatch/client.patch", PROFILES.sources(clean))
        self.assertIn("dispatch/client.patch", PROFILES.sources(study))
        self.assertEqual(study.comparison, reordered.comparison)
        app = HERE.parent
        inputs = read_json(app / "dispatch/profile/inputs.json")
        inputs["services"] = {k: inputs["services"][k] for k in reordered.labels}
        with TemporaryDirectory() as scratch:
            folder = Path(scratch)
            dump(folder / "inputs.json", inputs)
            hosts = PROFILES.verified_hosts(app / "burst/serial", reordered, folder)
            self.assertEqual(reordered.labels, tuple(hosts))
            self.assertEqual(hosts["leased"], hosts["threadpool"])
        with self.assertRaisesRegex(ValueError, "candidate"):
            replace(study, candidate="unknown")
        with self.assertRaisesRegex(ValueError, "sessions"):
            replace(study, workload=replace(study.workload, sessions=("missing",)))

    def test_dispatch_source_pins(self):
        """Reject a modern client substituted into a frozen capture and vice versa."""
        source = HERE.parent
        inputs = read_json(source / "dispatch/profile/inputs.json")
        study = DISPATCH["profile"]
        with TemporaryDirectory() as scratch:
            folder = Path(scratch)
            app = folder / "relocated"
            relocated = profiles.Profiles(Builder(app, folder / "conditions"))
            for name in (*inputs["sources"], "dispatch/source-pins.json"):
                path = app / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((source / name).read_bytes())

            def verify():
                """Replay the temporary manifest using the published serial control."""
                dump(folder / "inputs.json", inputs)
                relocated.verified_hosts(source / "burst/serial", study, folder)

            verify()
            queue = app / "dispatch/queue.patch"
            queue.write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError, "dispatch inputs"):
                verify()
            queue.write_bytes((source / "dispatch/queue.patch").read_bytes())
            inputs["version"] = 2
            with self.assertRaisesRegex(ValueError, "dispatch inputs"):
                verify()
            inputs["sources"] = relocated.sources(study)
            verify()
            del inputs["version"]
            with self.assertRaisesRegex(ValueError, "dispatch inputs"):
                verify()

    def test_context_allocation_evidence(self):
        """Replay both protocols, with only the ASP.NET adapter changing across leases."""
        folder = HERE.parent / "allocation/context"
        PROFILES.context(folder)
        hosts = PROFILES.context_hosts(
            folder / "fixed",
            HERE.parent / "burst/serial",
            CONTEXT_BUILDS["fixed"],
        )
        old = hosts["leased"]["binaries"]
        new = hosts["context"]["binaries"]
        self.assertEqual(
            {ASP_NET},
            {
                name
                for name in old.keys() | new.keys()
                if old.get(name) != new.get(name)
            },
        )
        with TemporaryDirectory() as temp:
            changed = read_json(folder / "fixed/inputs.json")
            changed["adapter"] = old[ASP_NET]
            dump(Path(temp) / "inputs.json", changed)
            with self.assertRaisesRegex(ValueError, "context build"):
                PROFILES.context_hosts(
                    Path(temp),
                    HERE.parent / "burst/serial",
                    CONTEXT_BUILDS["fixed"],
                )

    def test_command_allocation_types(self):
        """Own command and parameter storage but exclude SDK bindings and provider awaits."""
        rows = [
            {"type": "Npgsql.NpgsqlDataSourceCommand", "weight": 10},
            {"type": "Npgsql.NpgsqlCommand", "weight": 12},
            {
                "type": "System.Collections.Generic.List`1[Npgsql.NpgsqlBatchCommand]",
                "weight": 4,
            },
            {"type": "Npgsql.NpgsqlParameter[]", "weight": 20},
            {"type": "Npgsql.NpgsqlParameter", "weight": 50},
            {
                "type": "Cohesive.Adapters.Postgres.PostgresNpgsqlParameter[]",
                "weight": 40,
            },
            {"type": "StateMachineBox`1[Npgsql.NpgsqlCommand]", "weight": 60},
        ]
        weights = load.sampled_types(rows, 2)
        self.assertEqual(13, weights["commands"])
        self.assertEqual(35, weights["parameters"])
        self.assertEqual(48, weights["commandTotal"])

    def test_rebound_serial_controls(self):
        """Preserve the original query, dataset and boundary responses across SDK builds."""
        prior = HERE.parent / "burst/serial"
        serial = HERE.parent / "allocation/rebind/serial"
        self.assertEqual(
            read_json(prior / "boundaries/checked.json")["observations"],
            read_json(serial / "boundaries/checked.json")["observations"],
        )
        baseline = read_json(prior / "first/prepared.json")["hosts"]
        for trial in TRIALS:
            hosts = read_json(serial / trial / "prepared.json")["hosts"]
            for label, host in hosts.items():
                original = baseline[
                    "conventional" if label == "conventional" else "leased"
                ]
                with self.subTest(trial=trial, label=label):
                    for key in ("seed", "layout", "version"):
                        self.assertEqual(original[key], host[key])
                    self.assertEqual(
                        original["binaries"]["Npgsql.dll"],
                        host["binaries"]["Npgsql.dll"],
                    )
                    self.assertEqual(original["before"]["sql"], host["before"]["sql"])
                    self.assertEqual(
                        original["before"]["types"], host["before"]["types"]
                    )

    def test_request_allocation_groups(self):
        """Do not attribute a wrapper or operation object to the frame that created it twice."""
        rows = [
            {
                "type": "Microsoft.AspNetCore.Http.DefaultHttpRequest",
                "site": "Microsoft.AspNetCore.Http.HttpContextAccessor.set_HttpContext()",
                "weight": 10,
            },
            {
                "type": "Cohesive.Prelude.OperationContext",
                "site": "Cohesive.Adapters.AspNet.OperationContextApplicationBuilderExtensions.Create()",
                "weight": 6,
            },
            {
                "type": "HttpContextHolder",
                "site": "Microsoft.AspNetCore.Http.HttpContextAccessor.set_HttpContext()",
                "weight": 20,
            },
            {
                "type": "Scope",
                "site": "Cohesive.Prelude.AmbientOperationContextAccessor.Push()",
                "weight": 4,
            },
            {"type": "Other.OperationContext", "site": "Other.Create()", "weight": 40},
        ]
        rows.append(
            {
                "type": "RequestBinding",
                "site": "Cohesive.Adapters.AspNet.OperationContextApplicationBuilderExtensions.Invoke()",
                "weight": 8,
            }
        )
        traffic = load.request_allocations(rows, 2)
        self.assertEqual(4, traffic["scopedBinding"])
        self.assertEqual(5, traffic["httpObjects"])
        self.assertEqual(10, traffic["httpAccessor"])
        self.assertEqual(3, traffic["operation"])
        self.assertEqual(2, traffic["ambientPush"])
        self.assertEqual(24, sum(traffic.values()))

    def test_scope_allocation_evidence(self):
        """Replay actual 32-client controls and reject an unrelated assembly substitution."""
        folder = HERE.parent / "allocation/scope"
        PROFILES.scope(folder)
        with TemporaryDirectory() as temp:
            changed = read_json(folder / "inputs.json")
            changed["changed"]["Npgsql.dll"] = "different"
            dump(Path(temp) / "inputs.json", changed)
            with self.assertRaisesRegex(ValueError, "scope build"):
                PROFILES.scope(Path(temp))

    def test_operation_allocation_types(self):
        """Find inlined allocations and distinguish the middleware frame from its token."""
        rows = [
            {"type": "System.Security.Claims.ClaimsIdentity[]", "weight": 10},
            {"type": "AnonymousPrincipal", "weight": 2},
            {"type": "AnonymousFeature", "weight": 4},
            {"type": "OperationContextScope", "weight": 8},
            {"type": "Other.OperationContextScope", "weight": 20},
            {
                "type": "System.Threading.ExecutionContext",
                "site": "Other.Create()",
                "weight": 50,
            },
            {
                "type": "ThreeElementAsyncLocalValueMap",
                "site": "Cohesive.Adapters.AspNet.OperationContextApplicationBuilderExtensions+RequestOperationContextMiddleware+<InvokeAsync>d__2.MoveNext()",
                "weight": 14,
            },
            {
                "type": "Box[RequestOperationContextMiddleware+<InvokeAsync>d__2]",
                "weight": 12,
            },
        ]
        self.assertEqual(
            {
                "claims": 5,
                "snapshot": 3,
                "token": 4,
                "middlewareFrame": 6,
                "asyncState": 7,
            },
            load.operation_types(rows, 2),
        )

    def test_pooling_evidence(self):
        """Verify the same SDK on two connection lifetimes and preserve the counter failure."""
        root = HERE.parent / "pooling"
        PROFILES.pooling(root)
        study = concurrent_studies(Comparison.POOLING)["pooling"]
        self.assertEqual(("leased",), study.load.sessions)
        with self.assertRaisesRegex(ValueError, "pooled"):
            replace(study, pooled=("unknown",))
        result = read_json(root / "native/summary.json")["32"]
        self.assertEqual(
            [{"trial": "second", "batch": 36, "label": "pooled"}],
            result["invalidAllocationCounters"],
        )
        self.assertNotIn("bytesPerRequest", result["pooledVsConventional"])

    def test_native_matrix(self):
        """Recompute every normalized cost and reject missing or swapped measurements."""
        root = HERE.parent / "matrix-results"
        reference = matrix.replay(root, HERE.parent / "matrix")
        repeat = matrix.replay(HERE.parent / "matrix-repeat", HERE.parent / "matrix")
        matrix.regression_checks(reference, repeat)
        trial = load.read_trials(root)["first"]
        row = trial["observations"][0]
        for key, value in (("reader", "csharp"), ("ticks", [1]), ("allocated", 0)):
            with (
                self.subTest(key=key),
                self.assertRaisesRegex(ValueError, "native operation"),
            ):
                list(
                    matrix.batches({**trial, "observations": [{**row, key: value}]}, 0)
                )

    def test_basket_allocation_profiles(self):
        """Replay each marked pair against its own native matrix and process counters."""
        parent = HERE.parent
        root = parent / "authoring/basket"
        for folder, baseline in (
            (root / "allocation/before", root / "lookup/explicit"),
            (root / "allocation/after", root / "allocation/explicit"),
            (root / "rows/after", root / "rows/explicit"),
            (root / "integer/after", root / "integer/explicit"),
            (root / "boxing/after", root / "boxing/explicit"),
            (root / "typed/after", root / "typed/explicit"),
            (root / "async/after", root / "async/explicit"),
        ):
            result = basket.allocation_summary(folder, parent / "matrix", baseline)
            self.assertEqual(read_json(folder / "summary.json"), result)
            for reader in matrix.READERS:
                capture = read_json(folder / f"{reader}.json")
                self.assertEqual(16384, capture["count"])
                self.assertAlmostEqual(
                    sum(site["weight"] for site in capture["sites"]),
                    sum(result[reader]["sampledBytesPerRead"].values()) * 16384,
                )

    def test_basket_allocation_repeats_require_fresh_samples_on_the_original_build(
        self,
    ):
        """Replay the reversed trace order and reject reusing the original measurements."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "authoring/basket"
        for name in ("typed", "async"):
            baseline = root / name
            for pair in ("first", "second"):
                folder = root / "async/traces" / pair / name
                result = basket.repeated_allocation_summary(folder, source, baseline)
                self.assertEqual(read_json(folder / "summary.json"), result)
            with self.assertRaisesRegex(ValueError, "reused allocation samples"):
                basket.repeated_allocation_summary(baseline / "after", source, baseline)

    def test_basket_allocations_reject_unmatched_traces(self):
        """Reject crossed reader labels, different clients and missing samples."""
        parent = HERE.parent
        root = parent / "authoring/basket/allocation"
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            dump(folder / "csharp.json", read_json(root / "after/csharp.json"))
            sdk = read_json(root / "after/sdk.json")
            for change in ({"reader": "csharp"}, {"client": "0" * 64}, {"sites": []}):
                dump(folder / "sdk.json", {**sdk, **change})
                with self.assertRaises(ValueError):
                    basket.allocation_summary(
                        folder, parent / "matrix", root / "explicit"
                    )

    def test_basket_allocation_native_runs(self):
        """Confirm SQL identity, unchanged limits, matched comparisons and fresh trials."""
        basket_root = HERE.parent / "authoring/basket"
        for baseline, current in (
            ("lookup", "allocation"),
            ("allocation", "rows"),
            ("rows", "integer"),
            ("integer", "boxing"),
            ("integer", "typed"),
            ("typed", "async"),
        ):
            with self.subTest(current=current):
                self.check_basket_revision(
                    basket_root / baseline, basket_root / current
                )

    def check_basket_revision(self, old, root):
        """Check one SDK change against its own prior binary and corresponding explicit control."""
        source = HERE.parent / "matrix"
        repeat = matrix.repeat_summary(root / "repeat", source, old / "concise")
        self.assertEqual(read_json(root / "repeat/summary.json"), repeat)
        explicit = matrix.replay(root / "explicit", source)
        matrix.regression_checks(matrix.replay(old / "explicit", source), explicit)
        concise = matrix.authoring_summary(
            root / "concise", source, root / "explicit", study="authoring"
        )
        self.assertEqual(read_json(root / "concise/summary.json"), concise)
        matrix.regression_checks(repeat, concise)
        for label in ("explicit", "concise"):
            self.assertEqual(
                read_json(old / label / "definitions.json"),
                read_json(root / label / "definitions.json"),
            )
        self.assertEqual(
            read_json(root / "shared/summary.json"),
            basket.summarize(root / "shared", source, root / "explicit"),
        )

    def test_basket_closing_controls(self):
        """Bracket each change with fresh traffic on the same original concise client."""
        root = HERE.parent / "authoring/basket"
        for baseline, current in (
            ("allocation", "rows"),
            ("rows", "integer"),
            ("integer", "boxing"),
            ("integer", "typed"),
            ("typed", "async"),
        ):
            with self.subTest(current=current):
                self.check_basket_closing_control(root / baseline, root / current)

    def check_basket_closing_control(self, old, root):
        """Replay the closing control and check candidate ratios and trial independence."""
        source = HERE.parent / "matrix"
        closing = root / "closing"
        result = matrix.repeat_summary(closing, source, old / "concise")
        self.assertEqual(read_json(closing / "summary.json"), result)
        candidate = matrix.replay(
            root / "concise",
            source,
            patches=matrix.authoring_patches(source, "authoring"),
        )
        matrix.regression_checks(result, candidate)
        opening = read_json(root / "repeat/inputs.json")
        repeated = read_json(closing / "inputs.json")
        self.assertTrue(
            set(opening["trials"].values()).isdisjoint(repeated["trials"].values())
        )

    def test_sibling_index_replay(self):
        """Check the captured lookup plans, index usage and cold layout controls."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "siblings/join"
        report = sibling_indexes.summarize(root / "layouts", source, root)
        self.assertEqual(read_json(root / "layouts/summary.json"), report)
        indexes = ["line_ref", "note_ref"]
        for layout in ("native", "ordinal", "heap"):
            self.assertEqual(report[layout]["calls"], 3 * 12 * 24 * 4 * 8)
            for plans in report[layout]["server"].values():
                self.assertEqual(
                    plans["single"]["childIndexes"], [] if layout == "heap" else indexes
                )
                self.assertEqual(
                    plans["primary"]["childIndexes"],
                    indexes if layout == "ordinal" else [],
                )
                self.assertEqual(plans["single"]["scans"], {"lines": 1, "notes": 1})
        name = "first-native"
        trial = load.read_trials(root / "layouts", (name,))[name]
        trial["commands"]["single"] = trial["commands"]["primary"]
        with self.assertRaisesRegex(ValueError, "Unexpected sibling join"):
            sibling_indexes.plans(trial, "native")

    def test_rejected_sibling_replay(self):
        """Keep the materialized-join rejection independently replayable."""
        root = HERE.parent / "siblings/join/rejected"
        result = update_tail.summarize(
            root / "paired", HERE.parent / "matrix", root, study="sibling-join"
        )
        self.assertEqual(read_json(root / "paired/summary.json"), result)

    def test_sibling_cost_replay(self):
        """Replay the complete four-arm schedules against the uninstrumented matrix."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "siblings/cost"
        report = basket_latency.summarize(
            root / "profile",
            source,
            root / "baseline",
            probes=basket_latency.SIBLING_PROBES,
        )
        self.assertEqual(read_json(root / "profile/summary.json"), report)
        for label in ("timing", "query"):
            study = report[label]
            self.assertEqual(study["calls"], 3 * 12 * 24 * 4 * 128)
            for mode in ("batched", "interleaved"):
                self.assertEqual(
                    study[mode]["medianAssemble"]["sdkVsCsharp"]["pairs"], 18
                )

    def test_sibling_cost_layouts(self):
        """Verify observed index use and reject duplicate layouts or missing child rows."""
        root = HERE.parent / "siblings/cost/profile/scale"
        trial = load.read_trials(root, ("first",))["first"]
        layouts = basket_latency.scaled_plans(trial, 0)
        self.assertEqual(layouts["native"]["raw"]["childIndexes"], [])
        self.assertEqual(
            layouts["native"]["filtered"]["childIndexes"], ["line_ref", "note_ref"]
        )
        self.assertEqual(
            layouts["ordinal"]["raw"]["childIndexes"], ["line_ref", "note_ref"]
        )
        with self.assertRaisesRegex(ValueError, "index schedule"):
            basket_latency.scaled_plans(trial, 1)
        trial["evidence"]["native"]["noteCount"] -= 1
        with self.assertRaisesRegex(ValueError, "table sizes"):
            basket_latency.scaled_plans(trial, 0)

    def test_sibling_cost_rejects_drift(self):
        """Reject changed SQL, wrong fan-out, incomplete EXPLAINs and broken assembly clocks."""
        root = HERE.parent / "siblings/cost/profile/query"
        trial = load.read_trials(root, ("first",))["first"]
        with self.assertRaisesRegex(ValueError, "filter or limit"):
            basket_latency.sibling_plans(
                dict(
                    trial,
                    commands=dict(trial["commands"], filtered=trial["commands"]["raw"]),
                )
            )
        trial["plans"]["raw"]["Actual Rows"] = 23
        with self.assertRaisesRegex(ValueError, "sibling plan"):
            basket_latency.sibling_plans(trial)
        trial["plans"]["raw"]["Actual Rows"] = 24
        trial["backend"]["filtered"].pop()
        with self.assertRaisesRegex(ValueError, "execution sample"):
            basket_latency.sibling_plans(trial)
        row = trial["samples"][0]
        row["phases"]["sdk"][0]["Construct"] += 1
        with self.assertRaisesRegex(ValueError, "clock sample"):
            basket_latency.phase_metrics(
                [row],
                "sdk",
                row["ticks"]["sdk"],
                phases=basket_latency.SiblingProbe.phases,
            )

    def test_basket_latency_replay(self):
        """Verify every timing against the typed reader, plan, workload and published summary."""
        folder = HERE.parent / "authoring/basket/latency"
        source = HERE.parent / "matrix"
        baseline = folder.parent / "typed/explicit"
        result = basket_latency.summarize(folder, source, baseline)
        self.assertEqual(read_json(folder / "summary.json"), result)
        self.assertEqual(4 * 442368, sum(study["calls"] for study in result.values()))
        for study in result.values():
            for plans in study["setupPlans"].values():
                self.assertEqual("orders_pkey", plans["sdk"]["index"])
                self.assertIn("tenant =", plans["sdk"]["condition"])
                self.assertIn("id =", plans["sdk"]["condition"])
        for mode in basket.SCHEDULES:
            self.assertEqual(18, result["cost"][mode]["p99"]["sdkVsRaw"]["pairs"])

    def test_basket_clock_keeps_whole_calls_together(self):
        """Place the slowest read outside the p99 band and reject mismatched phase totals."""
        ticks = list(range(100, 200))
        rows = [{"Setup": 1, "Execute": t - 4, "Read": 2, "Finish": 1} for t in ticks]
        rows[0].update(Execute=1, Read=97)
        # Reverse acquisition order to require ranking by total latency.
        record = {"ticks": {"sdk": ticks[::-1]}, "phases": {"sdk": rows[::-1]}}
        values = basket_latency.phase_metrics([record], "sdk", ticks[::-1])
        self.assertEqual(198.5, values["nearP99Total"])
        self.assertEqual(2, values["nearP99Read"])
        rows[0]["Read"] = 98
        with self.assertRaisesRegex(ValueError, "Invalid basket clock"):
            basket_latency.phase_metrics([record], "sdk", ticks[::-1])
        record["phases"]["sdk"].pop()
        with self.assertRaisesRegex(ValueError, "Missing basket clock"):
            basket_latency.phase_metrics([record], "sdk", ticks[::-1])

    def test_basket_latency_rejects_changed_sql_controls(self):
        """Reject a different presence witness or predicate disguised as padding."""
        folder = HERE.parent / "authoring/basket/latency"
        for name, key, check in (
            ("binds", "two", basket_latency.check_variants),
            ("length", "padded", basket_latency.check_length),
        ):
            trial = load.read_trials(folder / name, ("first",))["first"]
            check(trial)
            trial["variants"][key] = "SELECT false"
            with self.assertRaises(ValueError):
                check(trial)

    def test_basket_cost_replays_the_lookup_change(self):
        """Tie both plan captures to the same query and require real two-key index conditions."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "authoring"
        cost = root / "basket/lookup"
        controls = []
        for folder, baseline in (
            (cost / "control", root / "reverse/explicit"),
            (cost / "optimized", cost / "explicit"),
        ):
            result = basket.cost_summary(folder, source, baseline)
            self.assertEqual(read_json(folder / "summary.json"), result)
            self.assertEqual(442368, result["calls"])
            for mode in basket.SCHEDULES:
                self.assertEqual(18, result[mode]["schemaVsSdk"]["pairs"])
            for trial in result["plans"].values():
                for name, scan in trial.items():
                    if name == "sdk" and folder == cost / "control":
                        self.assertEqual("Seq Scan", scan["scan"])
                        self.assertEqual(1024, scan["discarded"])
                    else:
                        self.assertEqual("orders_pkey", scan["index"])
                        self.assertIn("tenant =", scan["condition"])
                        self.assertIn("id =", scan["condition"])
                        self.assertEqual(0, scan["discarded"])
            controls.append(load.read_trials(folder, ("first",))["first"]["strategies"])
        before, after = controls
        self.assertEqual(before["schema"], after["schema"])
        self.assertNotEqual(before["sdk"]["sql"], after["sdk"]["sql"])

    def test_basket_cost_rejects_changed_query_or_plan(self):
        """Reject a different command, missing overflow bound or unexecuted plan."""
        folder = HERE.parent / "authoring/basket/lookup/optimized"
        data = load.read_trials(folder, ("first",))["first"]
        definition = read_json(folder.parent / "explicit/definitions.json")["basket"]
        with self.assertRaises(ValueError):
            basket.lookup_plan(data, "sdk", {**definition, "query": "other"})
        for command in (data["commands"]["schema"], data["commands"]["sdk"][:-1]):
            with self.assertRaises(ValueError):
                basket.lookup_plan(
                    {**data, "commands": {"sdk": command}}, "sdk", definition
                )
        data["plans"]["sdk"][0]["Plan"]["Actual Rows"] = 0
        with self.assertRaises(ValueError):
            basket.lookup_plan(data, "sdk", definition)

    def test_basket_lookup_matrix_and_shared_readers(self):
        """Verify all four query identities and the original regression budgets after the SQL change."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "authoring"
        cost = root / "basket/lookup"
        original = root / "reverse/explicit"
        explicit = cost / "explicit"
        concise = cost / "concise"
        matrix.regression_checks(
            matrix.replay(original, source), matrix.replay(explicit, source)
        )
        result = matrix.authoring_summary(concise, source, explicit, study="authoring")
        original_concise = matrix.replay(
            root / "exact",
            source,
            patches=matrix.authoring_patches(source, "authoring"),
        )
        matrix.regression_checks(original_concise, result)
        self.assertEqual(read_json(concise / "summary.json"), result)
        definitions = read_json(explicit / "definitions.json")
        self.assertEqual(definitions, read_json(concise / "definitions.json"))
        old = read_json(original / "definitions.json")
        self.assertEqual(
            {k: v["query"] for k, v in old.items()},
            {k: v["query"] for k, v in definitions.items()},
        )
        shared = cost / "shared"
        self.assertEqual(
            read_json(shared / "summary.json"),
            basket.summarize(shared, source, explicit),
        )

    def test_basket_adapter_crossover(self):
        """Replay the in-process comparison and require all six balanced preparation orders."""
        root = HERE.parent / "authoring/basket"
        folder = root / "tail/adapters"
        result = basket_tail.adapter_summary(folder, HERE.parent / "matrix", root)
        self.assertEqual(read_json(folder / "summary.json"), result)
        self.assertEqual(6, len(result["perProcess"]))
        for mode in basket.SCHEDULES:
            self.assertEqual(36, result[mode]["candidateVsControls"]["pairs"])

    def test_basket_controls_match_each_pair_of_sdk_builds(self):
        """Replay both schedules and ensure the new run uses the intended two revisions."""
        root = HERE.parent / "authoring/basket"
        for control, name in (
            ("integer", "boxing"),
            ("integer", "typed"),
            ("typed", "async"),
        ):
            with self.subTest(name=name):
                self.check_basket_controls(root, control, name)

    def check_basket_controls(self, root, control, name):
        """Reject swapped baselines, including the other build with typed integers."""
        folder = root / name / "tail"
        source = HERE.parent / "matrix"
        expected = {
            revision: read_json(root / revision / "concise/inputs.json")["sdk"]
            for revision in (control, name)
        }
        for path, replay in (
            (folder, basket_tail.summarize),
            (folder / "adapters", basket_tail.adapter_summary),
        ):
            with self.subTest(path=path):
                result = replay(
                    path, source, root, revisions=basket_tail.COMPARISONS[name]
                )
                self.assertEqual(read_json(path / "summary.json"), result)
                self.assertEqual(expected, result["revisions"])
                other = "boxing" if name == "typed" else "typed"
                with self.assertRaises(ValueError):
                    replay(path, source, root, revisions=basket_tail.COMPARISONS[other])

    def test_basket_statement_profiles_and_authoring(self):
        """Replay every matrix and profile from raw observations on its own pinned SDK."""
        self.check_basket_profiles("statement", basket_latency.READER_PROBES)

    def test_basket_two_slot_profiles_and_authoring(self):
        """Verify both parameter layouts, compiled readers and two-column index plans."""
        self.check_basket_profiles("parameters", basket_latency.TWO_SLOTS)

    def test_update_tail_replay(self):
        """Verify both SDK placements and compare fresh matrices to the original builds."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "writes"
        folder = root / "tail"
        result = update_tail.summarize(folder / "matched", source, root)
        self.assertEqual(read_json(folder / "matched/summary.json"), result)
        reverse = update_tail.summarize(
            folder / "reverse", source, root, reverse_order=True
        )
        self.assertEqual(read_json(folder / "reverse/summary.json"), reverse)
        first, second = (
            read_json(folder / label / "inputs.json")
            for label in ("matched", "reverse")
        )
        self.assertEqual(first["binaries"], second["binaries"])
        self.assertTrue(
            set(first["trials"].values()).isdisjoint(second["trials"].values())
        )
        matrices = []
        for variant in ("baseline", "candidate"):
            repeat = folder / variant
            matrix_result = matrix.repeat_summary(
                repeat, source, root / variant / "concise"
            )
            self.assertEqual(read_json(repeat / "summary.json"), matrix_result)
            matrices.append(matrix_result)
        matrix.regression_checks(*matrices)

    def test_write_tail_replay(self):
        """Replay each matched crossover and reject cross-labeled samples."""
        source = HERE.parent / "matrix"
        baseline = HERE.parent / "writes"
        archives = {
            "insert": (baseline, "latency/insert"),
            "optimistic": (baseline, "latency/optimistic"),
            "transaction": (baseline / "execution", "latency/transaction"),
            "typed-insert": (baseline / "result", "latency/insert"),
            "siblings": (baseline / "result", "siblings/paired"),
            "sibling-join": (HERE.parent / "siblings/join", "paired"),
        }
        self.assertEqual(set(archives), set(update_tail.MATCHED_STUDIES))
        for study, (root, relative) in archives.items():
            with self.subTest(study=study):
                folder = root / relative
                report = update_tail.summarize(folder, source, root, study=study)
                self.assertEqual(read_json(folder / "summary.json"), report)
        with self.assertRaisesRegex(ValueError, "Changed crossover operation"):
            update_tail.summarize(
                baseline / "latency/insert", source, baseline, study="optimistic"
            )

    def test_sibling_tail_reference(self):
        """Guard against comparing the read alert with the original write runs."""
        root = HERE.parent / "writes/result"
        ratios = update_tail.prior_ratios(HERE.parent / "matrix", root, "siblings")
        for label, ratio in ratios.items():
            alert = read_json(root / "latency" / label / "summary.json")
            self.assertEqual(ratio, alert["cases"]["siblings"]["p99Us"]["pairedRatio"])
        report = read_json(root / "siblings/paired/summary.json")
        self.assertEqual(report["operation"], "siblings")
        self.assertAlmostEqual(
            report["sensitivity"]["priorNewVsOld"],
            ratios["candidate"] / ratios["baseline"],
        )

        with self.assertRaisesRegex(ValueError, "Changed or repeated crossover inputs"):
            update_tail.summarize(
                root / "latency/insert", HERE.parent / "matrix", root, study="siblings"
            )

    def test_write_tail_matrix_repeats(self):
        """Require new measurements from both byte-identical optimized writer clients."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "writes"
        repeats = []
        for name in update_tail.REVISIONS:
            original = root / "state" / name / "matched"
            folder = root / "latency" / name
            result = matrix.repeat_summary(folder, source, original)
            self.assertEqual(read_json(folder / "summary.json"), result)
            repeats.append(result)
        matrix.regression_checks(*repeats)

    def test_write_tail_matched_repeats(self):
        """Reject duplicate trials and require lower SDK cost on each investigated operation."""
        source = HERE.parent / "matrix"
        writes_root = HERE.parent / "writes"
        for root, control, studies, operation, repeats in (
            (
                writes_root / "execution",
                "matched",
                ("matched", "repeat", "confirm"),
                "transaction",
                ("latency",),
            ),
            (
                writes_root / "result",
                "write-typed",
                matrix.SINGLE_WRITE_CONTROLS,
                "insert",
                ("latency", "siblings"),
            ),
        ):
            seen = set()
            for name in update_tail.REVISIONS:
                for study in studies:
                    seen.update(
                        read_json(root / name / study / "inputs.json")[
                            "trials"
                        ].values()
                    )
            # The same clients ran again for the sibling study. Keep one
            # digest set across both follow-ups and both SDK revisions.
            for repeat in repeats:
                matrices = []
                gaps = []
                for name in update_tail.REVISIONS:
                    folder = root / repeat / name
                    report = matrix.repeat_summary(
                        folder, source, root / name / control
                    )
                    self.assertEqual(read_json(folder / "summary.json"), report)
                    for digest in read_json(folder / "inputs.json")["trials"].values():
                        self.assertNotIn(digest, seen)
                        seen.add(digest)
                    matrices.append(report)
                    costs = report["cases"][operation]["bytes"]
                    gaps.append(costs["sdk"] - costs["csharp"])
                matrix.regression_checks(*matrices)
                self.assertLess(gaps[1], gaps[0])
                self.assertLess(
                    matrices[1]["cases"][operation]["bytes"]["sdk"],
                    matrices[0]["cases"][operation]["bytes"]["sdk"],
                )

    def test_write_tail_rejects_untyped_insert_control(self):
        """The same insert operation on untyped C# cannot substitute for the typed client."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "writes/result"
        with self.assertRaisesRegex(ValueError, "Matrix repeat changed build"):
            matrix.repeat_summary(
                root / "latency/candidate", source, root / "candidate/write-reuse"
            )
        with self.assertRaisesRegex(ValueError, "Changed or repeated crossover inputs"):
            update_tail.summarize(
                root.parent / "latency/insert", source, root, study="typed-insert"
            )

    def test_write_tail_duplicate_threshold_and_alignment(self):
        """Compare unsigned duplicate spreads to a relative change in either direction."""

        def trial(spreads, same, shifted):
            """Supply counts for one complete process in both timing schedules."""
            counts = {"sdkCalls": 8, "sameCycle": same, "shifted": shifted}
            return {
                "batched": {"matrixDuplicateSpreads": spreads},
                "interleaved": {"atCsharpP99": counts, "atOneMs": counts},
            }

        runs = {"first": trial([1.05, 1.25], 4, 1), "second": trial([1.3, 1.1], 1, 2)}
        for before, after in ((1.0, 1.25), (1.25, 1.0)):
            result = update_tail.matched_diagnostics(
                runs, {"baseline": before, "candidate": after}
            )
            self.assertEqual(after / before, result["priorNewVsOld"])
            self.assertEqual(2, result["atLeastPriorMagnitude"])
            self.assertEqual(4, result["duplicateWindows"])
            self.assertEqual(
                {
                    "sdkCalls": 16,
                    "sameCycle": 5,
                    "shifted": 3,
                    "moreAlignedProcesses": 1,
                },
                result["atOneMs"],
            )

    def test_update_tail_rejects_mixed_sdk(self):
        """Swapping only the state assembly must invalidate an otherwise correct clone."""
        root = HERE.parent / "writes"
        _, provider, identities, _ = update_tail.inputs(HERE.parent / "matrix", root)
        data = {
            "adapters": {
                "primary": identities["baseline"],
                "clone": identities["baseline"],
                "single": identities["candidate"],
            }
        }
        basket_variability.check_placement(
            data, "baseline", identities, arms=update_tail.ARMS
        )
        slot = provider.assemblies.index("Cohesive.Transitions.dll")
        mixed = identities["baseline"].split("/")
        mixed[slot] = identities["candidate"].split("/")[slot]
        data["adapters"]["clone"] = "/".join(mixed)
        with self.assertRaises(ValueError):
            basket_variability.check_placement(
                data, "baseline", identities, arms=update_tail.ARMS
            )

    def test_update_tail_duplicate_windows(self):
        """Take the median of ratios before comparing the two identical SDKs."""
        records = [
            {"ticks": {"primary": [a], "clone": [b], "single": [2 * c], "csharp": [c]}}
            for a, b, c in (
                (2, 3, 1),
                (4, 6, 2),
                (1, 99, 10),
                (1, 1, 3),
                (2, 2, 4),
                (3, 3, 5),
            )
        ]
        windows = list(update_tail.matrix_windows(records, 3))
        self.assertEqual({"primary": 2, "clone": 3, "single": 2}, windows[0])
        self.assertEqual(
            [1.5, 1.0], [update_tail.duplicate_spread(row) for row in windows]
        )
        with self.assertRaises(ValueError):
            list(update_tail.matrix_windows(records[:-1], 3))

    def test_update_tail_alignment_is_local_to_a_permutation(self):
        """Compare adjacent slow calls with a wrapped control from the same record."""
        row = {
            "ticks": {
                "primary": [5, 1, 1, 1],
                "clone": [1, 1, 1, 5],
                "single": [1, 1, 1, 1],
                "csharp": [5, 1, 1, 5],
            }
        }
        self.assertEqual(
            {"thresholdNs": 5, "sdkCalls": 2, "sameCycle": 2, "shifted": 0},
            update_tail.coincidence([row], 5),
        )

    def test_update_tail_window_checks(self):
        """A pause removes an entire matched window only from the sensitivity estimate."""
        names = (*update_tail.ARMS, "csharp")
        samples = []
        for mode in basket.SCHEDULES:
            labels = names if mode == "batched" else ("all",)
            for pause in (0, 1):
                times = {name: [100] for name in names}
                times["single"] = [90 if not pause else 900]
                pauses = dict.fromkeys(labels, 0)
                pauses[labels[0]] = pause
                samples.append(
                    {
                        "schedule": mode,
                        "ticks": times,
                        "pauses": pauses,
                        "allocated": dict.fromkeys(labels, 200),
                    }
                )
        data = {"samples": samples, "count": 1}
        results = {mode: {} for mode in basket.SCHEDULES}
        evidence = update_tail.counters(data, "baseline", results)
        for mode in basket.SCHEDULES:
            self.assertEqual(1, evidence[mode]["pauseFreeWindows"])
            self.assertEqual(2, evidence[mode]["windows"])
            self.assertAlmostEqual(0.9, results[mode]["pauseFreeP99"]["newVsOld"])
        samples[-1]["pauses"]["all"] = -1
        with self.assertRaisesRegex(ValueError, "pauses"):
            update_tail.counters(data, "baseline", results)

    def check_write_build(self, root):
        """Replay one SDK build against both declaration styles and the separate traces."""
        source = HERE.parent / "matrix"
        explicit = root / "explicit"
        concise = root / "concise"
        profile = root / "profile"
        reference = matrix.replay(explicit, source)
        result = matrix.authoring_summary(concise, source, explicit, study="authoring")
        self.assertEqual(read_json(concise / "summary.json"), result)
        summary = writes.summarize(profile, source, explicit)
        self.assertEqual(read_json(profile / "summary.json"), summary)
        return reference, result

    def test_write_profiles(self):
        """Recompute paired budgets and both independent allocation profiles."""
        source = HERE.parent / "matrix"
        matrices = []
        for build in ("baseline", "candidate"):
            root = HERE.parent / "writes" / build
            reference, result = self.check_write_build(root)
            repeat = matrix.repeat_summary(root / "repeat", source, root / "concise")
            self.assertEqual(read_json(root / "repeat/summary.json"), repeat)
            matrices.append((reference, result, repeat))
        for before, after in zip(*matrices, strict=True):
            matrix.regression_checks(before, after)

    def test_write_commands(self):
        """Isolate forwarding, then command reuse, with a separate matched C# control."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "writes/commands"
        baseline, before = self.check_write_build(root / "baseline")
        forward = matrix.replay(root / "forward/explicit", source)
        candidate, after = self.check_write_build(root / "candidate")
        matrix.regression_checks(baseline, forward)
        matrix.regression_checks(forward, candidate)
        matrix.regression_checks(baseline, candidate)
        matrix.regression_checks(before, after)
        control = writes.reuse_summary(
            root / "matched", source, root / "candidate/explicit"
        )
        self.assertEqual(read_json(root / "matched/summary.json"), control)

    def test_write_commands_reject_changed_adapter(self):
        """A matched writer comparison must keep the original SDK binaries."""
        root = HERE.parent / "writes/commands"
        inputs = read_json(root / "matched/inputs.json")
        inputs["binaries"]["Cohesive.Adapters.Postgres.dll"] = "0" * 64
        with TemporaryDirectory() as scratch:
            folder = Path(scratch)
            dump(folder / "inputs.json", inputs)
            with self.assertRaisesRegex(ValueError, "only the write matrix client"):
                writes.reuse_summary(
                    folder, HERE.parent / "matrix", root / "candidate/explicit"
                )

    def test_transaction_allocations(self):
        """Compare the same builds across token-only, matched and unfenced writes."""
        root = HERE.parent / "writes/transaction"
        source = HERE.parent / "matrix"
        reports = {}
        seen = set()
        for revision in ("baseline", "candidate"):
            folder = root / revision
            original = folder / "explicit"
            results = {"explicit": matrix.replay(original, source)}
            for study in ("write-typed-result", "write-pair", "write-pair-unfenced"):
                results[study] = writes.reuse_summary(
                    folder / study, source, original, study=study
                )
            for label, study in (
                ("repeat", "write-pair"),
                ("unfenced-repeat", "write-pair-unfenced"),
            ):
                results[label] = matrix.repeat_summary(
                    folder / label, source, folder / study
                )
            for study, summary in results.items():
                self.assertEqual(read_json(folder / study / "summary.json"), summary)
                manifest = read_json(folder / study / "inputs.json")
                for digest in manifest["trials"].values():
                    self.assertNotIn(digest, seen)
                    seen.add(digest)
            reports[revision] = results
            token = results["write-typed-result"]["cases"]["transaction"]["bytes"]
            matched = results["write-pair"]["cases"]["transaction"]["bytes"]
            simple = results["write-pair-unfenced"]["cases"]["transaction"]["bytes"]
            self.assertGreater(matched["csharp"], token["csharp"])
            self.assertLess(simple["sdk"], matched["sdk"])

        for study, previous in reports["baseline"].items():
            current = reports["candidate"][study]
            matrix.regression_checks(previous, current)
            self.assertLess(
                current["cases"]["transaction"]["bytes"]["sdk"],
                previous["cases"]["transaction"]["bytes"]["sdk"],
            )

    def test_transaction_mapping(self):
        """Isolate the measured batch overhead and reject substituted token archives."""
        root = HERE.parent / "writes/transaction"
        source = HERE.parent / "matrix"
        overhead = {}
        for revision in ("baseline", "candidate"):
            folder = root / revision
            probe = folder / "write-pair-map"
            amounts = writes.state_summary(
                probe, source, folder / "explicit", pair=True
            )
            self.assertEqual(read_json(probe / "summary.json"), amounts)
            overhead[revision] = (
                amounts["mappedPair"]
                - amounts["snapshotPair"]
                - amounts["canonicalRequests"]
            )
        self.assertGreater(overhead["baseline"], overhead["candidate"])
        self.assertLessEqual(abs(overhead["candidate"]), 16)
        with self.assertRaisesRegex(ValueError, "Changed native operation inputs"):
            writes.reuse_summary(
                root / "candidate/write-typed-result",
                source,
                root / "candidate/explicit",
                study="write-pair",
            )

    def test_write_result_controls(self):
        """Replay each writer combination and distinguish SDK savings from extra C# work."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "writes/result"
        reports = {}
        digests = set()
        for revision in ("baseline", "candidate"):
            build = root / revision
            original = build / "explicit"
            results = {"explicit": matrix.replay(original, source)}
            for study in matrix.SINGLE_WRITE_CONTROLS:
                folder = build / study
                result = writes.reuse_summary(folder, source, original, study=study)
                self.assertEqual(read_json(folder / "summary.json"), result)
                results[study] = result
            for name in results:
                for digest in read_json(build / name / "inputs.json")[
                    "trials"
                ].values():
                    self.assertNotIn(digest, digests)
                    digests.add(digest)
            reports[revision] = results

        before, after = reports["baseline"], reports["candidate"]
        for study in before:
            matrix.regression_checks(before[study], after[study])
            for operation in writes.OPERATIONS:
                previous = before[study]["cases"][operation]["bytes"]
                current = after[study]["cases"][operation]["bytes"]
                self.assertLess(current["sdk"], previous["sdk"])

        for results in reports.values():
            for operation in ("insert", "update", "optimistic"):
                costs = {
                    name: report["cases"][operation]["bytes"]["csharp"]
                    for name, report in results.items()
                }
                self.assertLess(costs["write-typed"], costs["write-reuse"])
                self.assertLess(costs["write-typed-result"], costs["write-result"])
                self.assertGreater(costs["write-result"], costs["write-reuse"])
                self.assertGreater(costs["write-typed-result"], costs["write-typed"])

    def test_write_result_rejects_changed_work(self):
        """A token-only client cannot stand in for one retaining the snapshot."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "writes/result/candidate"
        with self.assertRaisesRegex(ValueError, "Changed native operation inputs"):
            writes.reuse_summary(
                root / "write-typed",
                source,
                root / "explicit",
                study="write-typed-result",
            )

    def test_write_execution(self):
        """Rebuild allocation reports from raw trials, mapping counters and matched traces."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "writes/execution"
        comparisons = []
        runs = ("matched", "repeat", "confirm")
        seen = set()
        for label in ("baseline", "candidate"):
            build = root / label
            explicit = build / "explicit"
            matched = build / "matched"
            results = {}
            for study, replay, baseline in (
                ("matched", writes.reuse_summary, explicit),
                ("repeat", matrix.repeat_summary, matched),
                ("confirm", matrix.repeat_summary, matched),
                ("state", writes.state_summary, explicit),
                ("trace", writes.execution_summary, explicit),
            ):
                folder = build / study
                results[study] = replay(folder, source, baseline)
                self.assertEqual(read_json(folder / "summary.json"), results[study])
            results["explicit"] = matrix.replay(explicit, source)
            for study in ("explicit", *runs):
                hashes = read_json(build / study / "inputs.json")["trials"]
                for digest in hashes.values():
                    self.assertNotIn(digest, seen)
                    seen.add(digest)
            comparisons.append(results)
        before, after = comparisons
        for study in ("explicit", *runs):
            matrix.regression_checks(before[study], after[study])
        # The isolated mapper must not account for the improvement in the full writer.
        self.assertEqual(
            before["state"]["mapAndValidate"], after["state"]["mapAndValidate"]
        )
        for name in writes.OPERATIONS:
            for study in runs:
                old = before[study]["cases"][name]["bytes"]
                new = after[study]["cases"][name]["bytes"]
                self.assertLess(new["sdk"] - new["csharp"], old["sdk"] - old["csharp"])
            old = before["trace"]["operations"][name]["sdk"]
            new = after["trace"]["operations"][name]["sdk"]
            self.assertLess(new["mappedSamples"], old["mappedSamples"])

    def test_write_execution_rejects_unpinned_traces(self):
        """Reject valid-looking samples with a different build or missing reuse patch."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "writes/execution/baseline"
        trace = root / "trace"
        inputs = read_json(trace / "inputs.json")
        with TemporaryDirectory() as scratch:
            folder = Path(scratch)
            dump(
                folder / "inputs.json",
                {**inputs, "sources": matrix.sources(source, ())},
            )
            with self.assertRaisesRegex(ValueError, "write execution sources"):
                writes.execution_summary(folder, source, root / "explicit")
            dump(folder / "inputs.json", inputs)
            first = f"{writes.OPERATIONS[0]}-{matrix.READERS[0]}.json"
            dump(folder / first, {**read_json(trace / first), "client": "0" * 64})
            with self.assertRaisesRegex(
                ValueError, "Unpinned write execution binaries"
            ):
                writes.execution_summary(folder, source, root / "explicit")

    def test_write_state(self):
        """Replay the mapper, command-reuse controls and both native declaration styles."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "writes/state"
        previous = root.parent / "commands/candidate"
        current = root / "candidate"
        # Keep the original cross-session alert visible. Compare fresh repeats
        # of the exact clients separately from command-reuse and concise runs.
        old, before = self.check_write_build(previous)
        new, after = self.check_write_build(current)
        with self.assertRaisesRegex(SystemExit, "insert p99Us"):
            matrix.regression_checks(old, new)
        matrix.regression_checks(before, after)
        repeats = []
        matched = []
        for label, build in (("baseline", previous), ("candidate", current)):
            repeat = root / label / "repeat"
            result = matrix.repeat_summary(repeat, source, build / "explicit")
            self.assertEqual(read_json(repeat / "summary.json"), result)
            repeats.append(result)
            control = root / label / "control"
            explicit = build / "explicit"
            stages = writes.state_summary(control, source, explicit)
            self.assertEqual(read_json(control / "summary.json"), stages)
            reuse = root / label / "matched"
            result = writes.reuse_summary(reuse, source, explicit)
            self.assertEqual(read_json(reuse / "summary.json"), result)
            matched.append(result)
        matrix.regression_checks(*repeats)
        matrix.regression_checks(*matched)

    def test_write_state_rejects_stale_sources_and_bad_counters(self):
        """An older patch or a negative byte count must invalidate a mapping control."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "writes/state/candidate"
        original = read_json(root / "control/mapping.json")
        with TemporaryDirectory() as scratch:
            folder = Path(scratch)
            for change in ({"map": -1}, {"wrapperOnly": True}, {"sources": {}}):
                dump(folder / "mapping.json", {**original, **change})
                with self.assertRaisesRegex(ValueError, "typed write control"):
                    writes.state_summary(folder, source, root / "explicit")

    def test_write_profiles_reject_mismatched_evidence(self):
        """A swapped writer or unrelated mapping loop must invalidate the profile."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "writes/candidate"
        profile = root / "profile"
        mapping = read_json(profile / "mapping.json")
        with self.assertRaisesRegex(ValueError, "mapping control"):
            writes.mapping_costs({**mapping, "repetitions": 1}, source, mapping["sdk"])
        with TemporaryDirectory() as scratch:
            folder = Path(scratch)
            dump(folder / "mapping.json", mapping)
            for name in writes.OPERATIONS:
                for arm in matrix.READERS:
                    filename = f"{name}-{arm}.json"
                    record = read_json(profile / filename)
                    if filename == "insert-sdk.json":
                        record["writer"] = "csharp"
                    dump(folder / filename, record)
            with self.assertRaisesRegex(ValueError, "Wrong write operation or writer"):
                writes.summarize(folder, source, root / "explicit")

    def test_basket_wire_profiles(self):
        """Replay the wire controls, native plans, authoring matrices and same-artifact crossover."""
        self.check_basket_profiles(
            "wire", basket_latency.DIRECT_LIMIT, basket_latency.TWO_SLOTS
        )
        source = HERE.parent / "matrix"
        root = HERE.parent / "authoring/basket/wire"
        controls = root / "controls"
        result = basket_latency.summarize(
            controls,
            source,
            root / "baseline/explicit",
            probes=basket_latency.WIRE_PROBES,
        )
        self.assertEqual(read_json(controls / "summary.json"), result)
        self.check_lookup_plans(result)
        for arm in ("explicit", "concise"):
            self.assertEqual(
                read_json(root / "baseline" / arm / "definitions.json"),
                read_json(root / "candidate" / arm / "definitions.json"),
            )
        crossover = root / "crossover"
        report = basket_variability.summarize_statement(
            crossover,
            source,
            root,
            provider=basket_variability.WITH_SQL,
            same_statement=True,
        )
        self.assertEqual(read_json(crossover / "summary.json"), report)

    def test_basket_wire_rejects_mixed_commands(self):
        """Reject a substituted control and a bound that hides the overflow row."""
        root = HERE.parent / "authoring/basket/wire"
        control = load.read_trials(root / "controls/layout", ("first",))["first"]
        control["variants"]["narrow"] = control["variants"]["direct"]
        with self.assertRaisesRegex(ValueError, "wire controls"):
            basket_latency.check_wire(control)
        data = load.read_trials(root / "candidate/profile/phases", ("first",))["first"]
        definition = read_json(root / "candidate/explicit/definitions.json")["basket"]
        with self.assertRaisesRegex(ValueError, "query or bounds"):
            basket.lookup_plan(data, "sdk", definition)
        data["commands"]["sdk"] = (
            data["commands"]["sdk"].removesuffix("LIMIT 65") + "LIMIT 64"
        )
        with self.assertRaisesRegex(ValueError, "query or bounds"):
            basket.lookup_plan(data, "sdk", definition, direct=True)

    def test_basket_execute_profiles(self):
        """Replay both builds, task splits, backend samples and the matched adapter runs."""
        self.check_basket_profiles(
            "execute", basket_latency.TWO_SLOTS, basket_latency.TWO_SLOTS
        )
        source = HERE.parent / "matrix"
        root = HERE.parent / "authoring/basket/execute"
        controls = root / "controls"
        result = basket_latency.summarize(
            controls,
            source,
            root / "baseline/explicit",
            probes=basket_latency.EXECUTION_PROBES,
        )
        self.assertEqual(read_json(controls / "summary.json"), result)
        self.check_lookup_plans(result)
        crossover = root / "crossover"
        report = basket_variability.summarize_statement(
            crossover, source, root, provider=basket_variability.WITH_SQL
        )
        self.assertEqual(read_json(crossover / "summary.json"), report)
        for build in ("baseline", "candidate"):
            sql = read_json(root / build / "explicit/definitions.json")["basket"]["sql"]
            self.assertIn('COLLATE "C"', sql)
            self.assertIn("LEFT JOIN", sql)
            self.assertIn("$2", sql)
            self.assertNotIn("$3", sql)
            self.assertEqual("IS NOT NULL THEN TRUE END" in sql, build == "candidate")

    def test_basket_execute_requires_the_tenant_and_backend_samples(self):
        """Reject the duplicate-child control and partial PostgreSQL observations."""
        folder = HERE.parent / "authoring/basket/execute/controls/shape"
        readers = basket_latency.EXECUTION_PROBES["shape"].readers
        trials = load.read_trials(folder, ("first",))
        data = trials["first"]
        statements = data["variants"]
        before = statements["ordinary"]
        statements["ordinary"] = before.replace("o.tenant", "o.number")
        with self.assertRaisesRegex(ValueError, "lookup condition"):
            basket_latency.execution_evidence(trials, readers)
        statements["ordinary"] = before
        data["backend"]["ordinary"].pop()
        with self.assertRaisesRegex(ValueError, "PostgreSQL execution"):
            basket_latency.execution_evidence(trials, readers)

    def test_basket_execute_clock_includes_synchronously_completed_reads(self):
        """Allow a zero wait but reconstruct execution per call before taking medians."""
        rows = [
            {"Setup": 1, "Submit": a, "Await": b, "Read": 1, "Finish": 1}
            for a, b in ((8, 0), (2, 8), (3, 3))
        ]
        ticks = [sum(row.values()) for row in rows]
        records = [{"ticks": {"sql": ticks}, "phases": {"sql": rows}}]
        values = basket_latency.phase_metrics(records, "sql", ticks, split_execute=True)
        self.assertEqual(8, values["medianExecute"])
        rows[0].update(Submit=9, Await=-1)
        with self.assertRaisesRegex(ValueError, "clock sample"):
            basket_latency.phase_metrics(records, "sql", ticks, split_execute=True)

    def test_basket_decoder_profiles(self):
        """Replay typed-getter diagnostics and both unmodified builds at the same SQL shape."""
        self.check_basket_profiles(
            "decoder", basket_latency.TWO_SLOTS, basket_latency.TWO_SLOTS
        )
        source = HERE.parent / "matrix"
        root = HERE.parent / "authoring/basket/decoder"
        results = basket_latency.summarize(
            root / "controls",
            source,
            root / "baseline/explicit",
            probes=basket_latency.DECODER_PROBES,
        )
        self.assertEqual(read_json(root / "controls/summary.json"), results)
        self.check_lookup_plans(results)
        for arm in ("explicit", "concise"):
            self.assertEqual(
                read_json(root / "baseline" / arm / "definitions.json"),
                read_json(root / "candidate" / arm / "definitions.json"),
            )
        folder = root / "crossover"
        report = basket_variability.summarize_statement(
            folder,
            source,
            root,
            provider=basket_variability.WITH_SQL,
            same_statement=True,
        )
        self.assertEqual(read_json(folder / "summary.json"), report)
        with self.assertRaisesRegex(ValueError, "Expected a SQL change"):
            basket_variability.summarize_statement(
                folder, source, root, provider=basket_variability.WITH_SQL
            )

    def test_basket_decoder_rejects_a_compiler_change(self):
        """The prior parameter experiment changes SQL while retaining the logical query."""
        root = HERE.parent / "authoring/basket/parameters"
        with self.assertRaisesRegex(ValueError, "Decoder comparison changed the SQL"):
            basket_variability.summarize_statement(
                root / "crossover",
                HERE.parent / "matrix",
                root,
                provider=basket_variability.WITH_SQL,
                same_statement=True,
            )

    def check_basket_profiles(
        self, folder, candidate_probes, baseline_probes=basket_latency.PROBES
    ):
        """Check each build against its own inputs and compare logical queries and budgets."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "authoring/basket" / folder
        explicit_results = []
        concise_results = []
        queries = []
        for revision in basket_variability.STATEMENT:
            build = root / revision
            explicit = build / "explicit"
            concise = build / "concise"
            explicit_results.append(matrix.replay(explicit, source))
            api = matrix.authoring_summary(concise, source, explicit, study="authoring")
            concise_results.append(api)
            self.assertEqual(read_json(concise / "summary.json"), api)
            self.assertEqual(
                read_json(explicit / "definitions.json"),
                read_json(concise / "definitions.json"),
            )
            definitions = read_json(explicit / "definitions.json")
            queries.append({key: item["query"] for key, item in definitions.items()})
            shared = basket.summarize(build / "shared", source, explicit)
            self.assertEqual(read_json(build / "shared/summary.json"), shared)
            probes = baseline_probes if revision == "baseline" else candidate_probes
            profile = basket_latency.summarize(
                build / "profile", source, explicit, probes=probes
            )
            self.assertEqual(read_json(build / "profile/summary.json"), profile)
            self.check_lookup_plans(profile)
        self.assertEqual(*queries)
        matrix.regression_checks(*explicit_results)
        matrix.regression_checks(*concise_results)

    def check_lookup_plans(self, profile):
        """Require both indexed columns and zero discarded rows in every SDK probe."""
        for study in profile.values():
            for plan in study["setupPlans"].values():
                lookup = plan["sdk"]
                self.assertEqual("orders_pkey", lookup["index"])
                self.assertIn("tenant =", lookup["condition"])
                self.assertIn("id =", lookup["condition"])
                self.assertEqual(0, lookup["discarded"])

    def test_basket_statement_crossover(self):
        """Require matched queries and each adapter's own statement after switching roles."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "authoring/basket/statement"
        folder = root / "crossover"
        result = basket_variability.summarize_statement(folder, source, root)
        self.assertEqual(read_json(folder / "summary.json"), result)
        name, index, _ = next(basket_variability.launches(basket_variability.STATEMENT))
        data = load.read_trials(folder, (name,))[name]
        original = data["strategies"]
        first, second = original
        data["strategies"] = {first: original[second], second: original[first]}
        with self.assertRaisesRegex(ValueError, "Changed basket reader"):
            next(basket.verified_schedule(data, index, basket_tail.ADAPTERS, original))

    def test_basket_parameter_crossover(self):
        """Reject mixing the two SQL renderers even if the PostgreSQL adapter is unchanged."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "authoring/basket/parameters"
        folder = root / "crossover"
        provider = basket_variability.WITH_SQL
        report = basket_variability.summarize_statement(
            folder, source, root, provider=provider
        )
        self.assertEqual(read_json(folder / "summary.json"), report)
        versions = basket_variability.STATEMENT
        adapters = basket_variability.adapter_hashes(root, versions, provider)
        name, _, duplicate = next(basket_variability.launches(versions))
        data = load.read_trials(folder, (name,))[name]
        mixed = read_json(root / "baseline/shared/inputs.json")["binaries"]
        renderer = "Cohesive.Adapters.Sql.dll"
        mixed[renderer] = read_json(root / "candidate/shared/inputs.json")["binaries"][
            renderer
        ]
        data["adapters"]["clone"] = provider.identity(mixed)
        with self.assertRaisesRegex(ValueError, "Changed adapter placement"):
            basket_variability.check_placement(data, duplicate, adapters)

    def test_basket_variability_replays_fresh_pinned_builds(self):
        """Require new independent trials on the two SDK revisions from the original comparison."""
        root = HERE.parent / "authoring/basket"
        source = HERE.parent / "matrix"
        study = root / "variability"
        repeat = study / "repeat"
        original = root / "async/tail"
        fresh = basket_tail.summarize(
            repeat, source, root, revisions=("typed", "async")
        )
        self.assertEqual(read_json(repeat / "summary.json"), fresh)
        self.assertEqual(
            read_json(original / "summary.json")["revisions"], fresh["revisions"]
        )
        before = read_json(original / "inputs.json")
        after = read_json(repeat / "inputs.json")
        self.assertEqual(before["builds"], after["builds"])
        old = {item["sha"] for item in before["trials"]}
        self.assertTrue(old.isdisjoint(item["sha"] for item in after["trials"]))

        folder = study / "crossover"
        report = basket_variability.summarize(folder, source, root)
        self.assertEqual(read_json(folder / "summary.json"), report)
        self.assertEqual(fresh["revisions"], report["revisions"])
        self.assertEqual(1769472, report["calls"])
        for mode in basket.SCHEDULES:
            self.assertEqual(6, len(report[mode]["processP99"]["byPair"]))

    def test_basket_variability_cancels_position_bias(self):
        """Give the single slot a fixed 2x penalty and the candidate a real 10% slowdown."""
        processes = {}
        for name, _, duplicate in basket_variability.launches():
            if duplicate == "typed":
                ticks = {"rows": [100], "clone": [100], "integer": [220]}
            else:
                ticks = {"rows": [110], "clone": [110], "integer": [200]}
            ratio, spread = basket_variability.contrast(
                ticks, duplicate, load.percentile
            )
            self.assertEqual(1, spread)
            processes[name] = {
                mode: {"processP99": {"newVsOld": ratio, "duplicateSpread": spread}}
                for mode in basket.SCHEDULES
            }
        result = basket_variability.pair_summary(processes)
        for mode in basket.SCHEDULES:
            self.assertAlmostEqual(1.1, result[mode]["processP99"]["pairedRatio"])
            self.assertEqual(0, result[mode]["processP99"]["candidateLower"])

    def test_basket_variability_distinguishes_a_noisy_duplicate_from_a_code_change(
        self,
    ):
        """The duplicate spread is unsigned, independent of the new/old direction."""
        ticks = {"rows": [100], "clone": [144], "integer": [120]}
        for revision in ("typed", "async"):
            ratio, spread = basket_variability.contrast(ticks, revision, median)
            self.assertEqual(1, ratio)
            self.assertEqual(1.44, spread)

    def test_basket_variability_rejects_repeated_or_reordered_launches(self):
        """Keep the two placements adjacent and refuse to reuse the original measured calls."""
        root = HERE.parent / "authoring/basket"
        source = HERE.parent / "matrix"
        manifest = root / "variability/crossover/inputs.json"
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for change in ("order", "reuse"):
                record = read_json(manifest)
                if change == "order":
                    record["order"].reverse()
                else:
                    prior = read_json(root / "async/tail/adapters/inputs.json")
                    record["trials"][record["order"][0]] = prior["trials"][
                        "first.json.gz"
                    ]
                dump(folder / "inputs.json", record)
                with self.assertRaisesRegex(ValueError, "repeated crossover inputs"):
                    basket_variability.summarize(folder, source, root)

    def test_basket_variability_rejects_the_wrong_duplicate(self):
        """A correctly hashed sample with the wrong loaded adapter must still fail replay."""
        root = HERE.parent / "authoring/basket"
        folder = root / "variability/crossover"
        sample = load.read_trials(folder, ("first-duplicate-typed",))[
            "first-duplicate-typed"
        ]
        sample["adapters"]["clone"] = sample["adapters"]["integer"]
        with self.assertRaisesRegex(ValueError, "adapter placement"):
            basket_variability.check_placement(
                sample, "typed", basket_variability.reference(root)[1]
            )

    def test_basket_async_reader_stages_and_adapter_medians(self):
        """Tie the two timing probes and the same-process medians to the exact reader builds."""
        root = HERE.parent / "authoring/basket"
        source = HERE.parent / "matrix"
        folder = root / "async/reader"
        report = basket_latency.summarize(
            folder, source, root / "async/explicit", probes=basket_latency.READER_PROBES
        )
        self.assertEqual(read_json(folder / "summary.json"), report)
        self.assertEqual({"cost", "phases"}, set(report))
        adapters = root / "async/tail/adapters"
        comparison = basket_tail.adapter_summary(
            adapters, source, root, revisions=("typed", "async"), statistic=median
        )
        self.assertEqual(read_json(adapters / "p50.json"), comparison)
        for mode in basket.SCHEDULES:
            self.assertEqual(36, comparison[mode]["candidateVsControls"]["pairs"])
            self.assertEqual(
                18, report["phases"][mode]["medianRead"]["sdkVsRaw"]["pairs"]
            )

    def test_basket_adapter_control_weight(self):
        """Compare each candidate to the mean of two equally sized control quantiles."""
        result = basket_tail.block_effects(
            [
                {"integer": 5, "rows": 2, "clone": 6, "csharp": 2},
                {"integer": 8, "rows": 12, "clone": 8, "csharp": 4},
            ]
        )
        self.assertAlmostEqual(1.025, result["candidateVsControls"]["pairedRatio"])
        self.assertEqual(1, result["candidateVsControls"]["faster"])
        self.assertEqual(-0.5, result["differenceUs"])

    def test_basket_tail_replay(self):
        """Verify hashes, process order, SDK identities and all paired basket measurements."""
        root = HERE.parent / "authoring/basket"
        result = basket_tail.summarize(root / "tail", HERE.parent / "matrix", root)
        self.assertEqual(read_json(root / "tail/summary.json"), result)
        for runs in result["pairs"].values():
            self.assertEqual(6, len(runs))
            for index, pair in enumerate(runs.values()):
                self.assertEqual(
                    ["rows", "integer"] if index % 2 == 0 else ["integer", "rows"],
                    list(pair),
                )

    def test_basket_tail_rejects_reordered_or_reused_trials(self):
        """Keep trial pairing meaningful even when every individual file is genuine."""
        root = HERE.parent / "authoring/basket"
        record = read_json(root / "tail/inputs.json")
        first, second, *rest = record["trials"]
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            name = first["name"] + ".json.gz"
            (path / name).write_bytes((root / "tail" / name).read_bytes())
            for trials in (
                [second, first, *rest],
                [first, {**second, "sha": first["sha"]}, *rest],
            ):
                dump(path / "inputs.json", {**record, "trials": trials})
                with self.assertRaisesRegex(ValueError, "repeated or reordered"):
                    basket_tail.checked_manifest(path, HERE.parent / "matrix", root)

    def test_basket_tail_takes_percentiles_after_combining_permutations(self):
        """Thirty-one slow calls reach p99 across 3,072 calls even in a single permutation."""
        source = HERE.parent / "authoring/basket/rows"
        expected = read_json(source / "concise/definitions.json")["basket"]
        data = load.read_trials(source / "shared", ("first",))["first"]
        for sample in data["samples"]:
            sample["ticks"]["concise"] = [1000] * 128
        ticks = data["samples"][0]["ticks"]["concise"]
        ticks[:31] = [9000] * 31
        first, second = list(
            basket.checked_blocks(data, 0, expected, statistic=load.percentile)
        )[:2]
        self.assertEqual(9, first[1]["concise"])
        self.assertEqual(1, second[1]["concise"])
        ticks[30] = 1000
        _, changed = next(
            basket.checked_blocks(data, 0, expected, statistic=load.percentile)
        )
        self.assertEqual(1, changed["concise"])

    def test_basket_tail_uses_paired_process_ratios(self):
        """Cancel common slowdowns and preserve which revision led each adjacent pair."""

        def sample(ticks):
            """Give both readers the same time scale within this process."""
            return {
                "tail": basket_tail.measurement(
                    [{"sdk": ticks[0], "csharp": ticks[1]}], "sdk"
                )
            }

        pairs = {
            "a": {"rows": sample((10, 10)), "integer": sample((200, 100))},
            "b": {"integer": sample((5, 10)), "rows": sample((10, 10))},
        }
        result = basket_tail.paired_effects(pairs, "tail")
        self.assertEqual(2.0, result["previousFirst"])
        self.assertEqual(0.5, result["candidateFirst"])
        self.assertEqual(1.25, result["pairedRatio"])
        self.assertEqual(1, result["candidateLower"])

    def test_basket_crossover_replay(self):
        """Require balanced process, call and preparation orders in the archived basket measurements."""
        root = HERE.parent / "authoring"
        paired = root / "basket/shared"
        result = basket.summarize(
            paired, HERE.parent / "matrix", root / "reverse/explicit"
        )
        self.assertEqual(read_json(paired / "summary.json"), result)
        self.assertEqual(884736, result["calls"])
        for mode in basket.SCHEDULES:
            self.assertEqual(36, result[mode]["conciseVsControls"]["pairs"])

    def test_basket_crossover_rejects_drift(self):
        """Reject reused permutations, incorrect plans and incomplete or nonpositive samples."""
        root = HERE.parent / "authoring"
        expected = read_json(root / "reverse/explicit/definitions.json")["basket"]
        first = load.read_trials(root / "basket/shared", ("first",))["first"]
        sample = first["samples"][0]
        for field, value in (
            ("assembly", first["assembly"][::-1]),
            ("strategies", {}),
            ("samples", first["samples"][:-1]),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                list(basket.checked_blocks({**first, field: value}, 0, expected))
        for field, value in (
            ("order", first["samples"][1]["order"]),
            ("schedule", "interleaved"),
            ("ticks", {**sample["ticks"], "explicit": [0] * matrix.COUNT}),
            ("ticks", {**sample["ticks"], "clone": [1]}),
        ):
            data = {
                **first,
                "samples": [{**sample, field: value}, *first["samples"][1:]],
            }
            with self.subTest(field=field), self.assertRaises(ValueError):
                list(basket.checked_blocks(data, 0, expected))

    def test_basket_controls_have_equal_weight_within_each_block(self):
        """Use the matched mean even when the two control p50s disagree."""
        result = basket.block_summary(
            [
                {"explicit": 2, "clone": 6, "concise": 3, "csharp": 1},
                {"explicit": 6, "clone": 2, "concise": 4, "csharp": 1},
            ]
        )
        self.assertEqual(0.875, result["conciseVsControls"]["pairedRatio"])
        self.assertEqual(1, result["conciseVsControls"]["faster"])

    def test_basket_matrix_repeats(self):
        """Require new traffic from the archived binaries and replay both collection orders."""
        root = HERE.parent / "authoring"
        seen = set()
        runs = {}
        for variant, original in (
            ("explicit", "reverse/explicit"),
            ("concise", "exact"),
        ):
            for order in ("first", "second"):
                folder = root / "basket" / order / variant
                summary = matrix.repeat_summary(
                    folder, HERE.parent / "matrix", root / original
                )
                self.assertEqual(read_json(folder / "summary.json"), summary)
                hashes = read_json(folder / "inputs.json")["trials"].values()
                self.assertTrue(seen.isdisjoint(hashes))
                seen.update(hashes)
                runs[order, variant] = summary
                matrix.regression_checks(
                    read_json(root / original / "summary.json"), summary
                )
        for order in ("first", "second"):
            matrix.regression_checks(runs[order, "explicit"], runs[order, "concise"])
        source = HERE.parent / "matrix"
        with self.assertRaisesRegex(ValueError, "Reused"):
            matrix.repeat_summary(root / "exact", source, root / "exact")
        with self.assertRaisesRegex(ValueError, "changed build"):
            matrix.repeat_summary(root / "exact", source, root / "reverse/explicit")

    def test_authoring_comparison(self):
        """Replay both collection orders and require the original SDK and query patch."""
        root = HERE.parent / "authoring"
        source = HERE.parent / "matrix"
        pairs = (
            ("forward/concise", "forward/explicit", "authoring-direct"),
            ("reverse/concise", "reverse/explicit", "authoring-direct"),
            ("exact", "forward/explicit", "authoring"),
        )
        for run, control, study in pairs:
            with self.subTest(run=run):
                candidate = root / run
                baseline = root / control
                self.assertEqual(
                    read_json(candidate / "summary.json"),
                    matrix.authoring_summary(candidate, source, baseline, study=study),
                )
                with self.assertRaisesRegex(
                    ValueError, "Changed native operation inputs"
                ):
                    matrix.replay(candidate, source)
                with TemporaryDirectory() as scratch:
                    altered = Path(scratch)
                    inputs = read_json(candidate / "inputs.json")
                    inputs["sdk"] = "0" * 40
                    dump(altered / "inputs.json", inputs)
                    with self.assertRaisesRegex(ValueError, "changed SDK"):
                        matrix.authoring_summary(altered, source, baseline, study=study)

    def test_authoring_artifacts_and_repeat_alert(self):
        """Compare generated commands and preserve the basket alert on the second control."""
        root = HERE.parent / "authoring"
        reference = read_json(root / "reverse/explicit/definitions.json")
        direct = read_json(root / "reverse/concise/definitions.json")
        self.assertEqual(set(reference), {"basket", "detail", "bins", "page"})
        self.assertEqual(reference, read_json(root / "exact/definitions.json"))
        self.assertEqual(
            [key for key in reference if reference[key] != direct[key]], ["page"]
        )
        with self.assertRaises(SystemExit) as failure:
            matrix.authoring_summary(
                root / "exact",
                HERE.parent / "matrix",
                root / "reverse/explicit",
                study="authoring",
            )
        alerts = str(failure.exception).splitlines()[1:]
        self.assertEqual([line.split(":")[0] for line in alerts], ["basket p50Us"])

    def test_sibling_profiles(self):
        """Bind each allocation capture to its actual SDK and independently measured traffic."""
        root = HERE.parent / "siblings"
        source = HERE.parent / "matrix"
        for name in ("control", "projection", "native"):
            with self.subTest(name=name):
                folder = root / name
                record = read_json(folder / "profile.json")
                result = matrix.profile_summary(record, source, folder)
                timed = read_json(folder / "summary.json")["cases"]["siblings"][
                    "bytes"
                ]["sdk"]
                self.assertAlmostEqual(result["bytesPerCall"] / timed, 1, delta=0.05)
                self.assertEqual(record["strategies"]["detail"], name != "control")
        folder = root / "native"
        record = read_json(folder / "profile.json")
        with self.assertRaisesRegex(ValueError, "profile inputs"):
            matrix.profile_summary(record, source, root / "projection")
        with self.assertRaisesRegex(ValueError, "traffic"):
            matrix.profile_summary(
                {**record, "allocated": record["allocated"] * 2}, source, folder
            )
        with self.assertRaisesRegex(ValueError, "profile inputs"):
            matrix.profile_summary({**record, "patch": "0" * 64}, source, folder)

    def test_sibling_trials(self):
        """Recompute the paired results against the same-session unmodified SDK."""
        root = HERE.parent / "siblings"
        source = HERE.parent / "matrix"
        control = matrix.replay(root / "control", source)
        for name in ("projection", "projection-repeat", "native", "repeat"):
            with self.subTest(name=name):
                candidate = matrix.replay(root / name, source)
                matrix.regression_checks(control, candidate)
                self.assertEqual(
                    candidate["strategies"], {**control["strategies"], "detail": True}
                )

    def test_scalar_probe(self):
        """Reconcile both arms and attribute the difference to opening text fields."""
        root = HERE.parent / "scalars"
        source = HERE.parent / "matrix"
        result = pagination.summarize_scalars(root / "probe", source, root / "control")
        self.assertEqual(result, read_json(root / "probe/summary.json"))
        task = result["bytesPerPage"]["task"]
        positioned = result["bytesPerPage"]["positioned"]
        for field in ("textCopy", "numberRead", "boxes", "arrays", "collection"):
            self.assertEqual(task[field], positioned[field])
        self.assertGreater(result["savedAtOpen"], task["arrays"] + task["collection"])
        self.assertEqual(
            result["savedAtOpen"], task["textOpen"] - positioned["textOpen"]
        )
        with self.assertRaisesRegex(ValueError, "inputs"):
            pagination.summarize_scalars(root / "probe", source, root / "native")

    def test_scalar_probe_rejects_invalid_counts(self):
        """Reject reordered arms, wrong row counts and inconsistent allocation windows."""
        import gzip
        import json

        path = HERE.parent / "scalars/probe/scalars.json.gz"
        data = json.loads(gzip.decompress(path.read_bytes()))
        first, *rest = data["observations"]
        for change in (
            {"positioned": not first["positioned"]},
            {"rows": first["rows"] - 1},
            {"pending": 2 * first["rows"] + 1},
            {"arrays": -1},
            {"allocated": first["textOpen"]},
        ):
            with (
                self.subTest(change=change),
                self.assertRaisesRegex(ValueError, "allocation batch"),
            ):
                pagination.scalar_report({"observations": [{**first, **change}, *rest]})

    def check_page_allocations(self, root):
        """Replay both builds against the control and check unchanged strategies and lower allocation."""
        source = HERE.parent / "matrix"
        control = matrix.replay(root / "control", source)
        revision = read_json(root / "native/inputs.json")["sdk"]
        self.assertNotEqual(revision, read_json(root / "control/inputs.json")["sdk"])
        for run in ("native", "repeat"):
            trial = matrix.replay(root / run, source)
            self.assertEqual(read_json(root / run / "inputs.json")["sdk"], revision)
            self.assertEqual(trial["strategies"], control["strategies"])
            self.assertEqual(trial["runtime"], control["runtime"])
            self.assertLess(
                trial["cases"]["page"]["bytes"]["pairedRatio"],
                control["cases"]["page"]["bytes"]["pairedRatio"],
            )

    def test_socket_profile(self):
        """Replay every execution and verify the same SQL received less response traffic."""
        root = HERE.parent / "socket"
        source = HERE.parent / "matrix"
        result = delivery.summarize(root / "profile", source, root / "control")
        self.assertEqual(result, read_json(root / "profile/summary.json"))
        for mode in result.values():
            for label in ("csharp", "sdk"):
                self.assertLess(
                    mode[label + "NoReset"]["mean"]["size"], mode[label]["mean"]["size"]
                )
                self.assertEqual(mode[label]["calls"], mode[label + "NoReset"]["calls"])
        with self.assertRaisesRegex(ValueError, "socket inputs"):
            delivery.summarize(root / "profile", source, root / "native")

    def test_socket_rejects_lost_durations_and_misordered_reads(self):
        """Reject a wrong backend count, a missing duration and a duplicated receive sequence."""
        import gzip
        import json

        root = HERE.parent / "socket"
        data = json.loads(
            gzip.decompress((root / "profile/first-logged.json.gz").read_bytes())
        )
        runtime = read_json(root / "control/summary.json")["runtime"]
        server = data["server"]["sdk"]
        lost = server.pop()
        with self.assertRaisesRegex(ValueError, "executions"):
            list(delivery.observations(data, "logged", runtime))
        server.append(lost)
        first = data["observations"][0]
        before = data["before"][first["arm"]]
        previous = before["pid"]
        before["pid"] = -1
        with self.assertRaisesRegex(ValueError, "executions"):
            list(delivery.observations(data, "logged", runtime))
        before["pid"] = previous
        point = delivery.Timing(*map(int, first["timing"].split(":")))
        first["timing"] = ":".join(map(str, point._replace(ordinal=point.ordinal + 1)))
        with self.assertRaisesRegex(ValueError, "socket timing"):
            list(delivery.observations(data, "logged", runtime))

    def test_retained_evidence(self):
        """Rebuild each allocation profile and all six paired session trials offline."""
        self.check_session_evidence(HERE.parent / "retained")

    def test_text_acquisition_evidence(self):
        """Replay text acquisition profiles, checked trials and independent traces."""
        self.check_reader_evidence(
            HERE.parent / "text-read",
            delivery.summarize_text_read,
            pagination.summarize_text_cross,
        )

    def test_text_acquisition_pair(self):
        """Require equal-clock trials to select the expected path for every field."""
        root = HERE.parent / "text-read"
        source = HERE.parent / "matrix"
        folder = root / "paired"
        self.assertEqual(
            delivery.summarize_text_pair(folder, source, root / "native"),
            read_json(folder / "summary.json"),
        )
        data = pagination.read_probe(
            folder / "first", source, root / "native", "text-pair"
        )
        rows = data["observations"]
        stream = rows[1]
        with self.assertRaisesRegex(ValueError, "short stream count"):
            delivery.row_batches(
                [rows[0], stream | {"costs": stream["costs"] | {"ShortFields": 0}}],
                "ShortFields",
            )

    def test_text_acquisition_accounting(self):
        """Reject a mixed reader identity, impossible field counts and overlapping timings."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "text-read"
        for name, baseline, counter in (
            ("previous", "control", "Prepared"),
            ("optimized", "native", "Inline"),
        ):
            data = pagination.read_probe(
                root / name / "first", source, root / baseline, "text-read"
            )
            rows = data["observations"]
            batch = rows[2]
            costs = batch["costs"]
            for change in (
                {counter: costs["Strings"] + 1},
                {"Release": costs["Text"]},
                {"Open": costs["Text"] + 1},
            ):
                with (
                    self.subTest(name=name, change=change),
                    self.assertRaisesRegex(ValueError, "text acquisition"),
                ):
                    delivery.row_batches(
                        [*rows[:2], batch | {"costs": costs | change}], counter
                    )
            with self.assertRaisesRegex(ValueError, "row loop batch"):
                delivery.row_batches(
                    rows, "Prepared" if counter == "Inline" else "Inline"
                )

    def test_row_loop_evidence(self):
        """Rebuild both row diagnostics, every session profile and the retained crossover."""
        self.check_reader_evidence(
            HERE.parent / "row-loop",
            delivery.summarize_row_loop,
            pagination.summarize_row_cross,
        )

    def check_reader_evidence(self, root, summarize, crossover):
        """Reject swapped SDK identities and compare each replay to its saved report."""
        source = HERE.parent / "matrix"
        self.check_tiered_evidence(root)
        for name, baseline in (("previous", "control"), ("optimized", "native")):
            folder = root / name
            summary = summarize(folder, source, root / baseline)
            self.assertEqual(summary, read_json(folder / "summary.json"))
            with self.assertRaisesRegex(ValueError, "pagination inputs"):
                summarize(
                    folder,
                    source,
                    root / ("native" if baseline == "control" else "control"),
                )
        folder = root / "crossover"
        self.assertEqual(
            crossover(folder, source, root / "native"),
            read_json(folder / "summary.json"),
        )

    def test_repeated_probe_requires_distinct_trials_with_identical_binaries(self):
        """Reject duplicate captures and a changed client before combining round ratios."""
        root = HERE.parent / "row-loop/previous"
        with TemporaryDirectory() as directory:
            scratch = Path(directory)
            for name in ("first", "second", "third"):
                (scratch / name).mkdir()
                dump(
                    scratch / name / "inputs.json",
                    read_json(root / name / "inputs.json"),
                )
            for field, value in (
                ("trial", read_json(root / "first/inputs.json")["trial"]),
                ("client", "0" * 64),
            ):
                dump(
                    scratch / "third/inputs.json",
                    read_json(root / "third/inputs.json") | {field: value},
                )
                with (
                    self.subTest(field=field),
                    self.assertRaisesRegex(ValueError, "independent trials"),
                ):
                    pagination.repeated_probe(scratch)

    def test_row_loop_rejects_overlapping_clocks_and_wrong_workloads(self):
        """Reject clocks in the wrong mode, nested costs outside text and incomplete pages."""
        root = HERE.parent / "row-loop"
        data = pagination.read_probe(
            root / "previous/first",
            HERE.parent / "matrix",
            root / "control",
            "row-loop",
        )
        rows = data["observations"]
        for index, change in (
            (0, {"Advance": 1}),
            (1, {"Rows": 0}),
            (2, {"Loop": -1}),
            (2, {"Charge": 0}),
            (2, {"Acquire": rows[2]["costs"]["Text"] + 1}),
            (3, {"Integer": rows[3]["costs"]["Loop"]}),
        ):
            batch = rows[index]
            altered = batch | {"costs": batch["costs"] | change}
            with (
                self.subTest(change=change),
                self.assertRaisesRegex(ValueError, "row loop"),
            ):
                delivery.row_batches([*rows[:index], altered])
        with self.assertRaisesRegex(ValueError, "row loop batch"):
            delivery.row_batches(rows[1:])

    def test_command_evidence(self):
        """Replay all command profiles, unmodified sessions and three-commit crossover."""
        root = HERE.parent / "command"
        self.check_tiered_evidence(root)
        source = HERE.parent / "matrix"
        for arm, baseline in (("prior", "control"), ("current", "native")):
            folder = root / arm
            summary = delivery.summarize_command(
                folder, source, HERE.parent / "boxing" / baseline
            )
            self.assertEqual(summary, read_json(folder / "summary.json"))
        folder = root / "bound"
        self.assertEqual(
            delivery.summarize_command(folder, source, root / "native"),
            read_json(folder / "summary.json"),
        )
        folder = root / "crossover"
        self.assertEqual(
            pagination.summarize_command_cross(folder, source, root / "native"),
            read_json(folder / "summary.json"),
        )

    def test_command_accounting(self):
        """Reject negative phases, misattributed bytes and totals beyond process deltas."""
        root = HERE.parent / "command"
        data = pagination.read_probe(
            root / "current",
            HERE.parent / "matrix",
            HERE.parent / "boxing/native",
            "command",
        )
        rows = data["observations"]
        sample = rows[0]["samples"][0]
        for change in ({"Setup": -1}, {"Slots": 8}, {"Execute": 0}):
            with (
                self.subTest(change=change),
                self.assertRaisesRegex(ValueError, "command sample"),
            ):
                delivery.command_report(
                    [
                        {
                            **rows[0],
                            "samples": [sample | change, *rows[0]["samples"][1:]],
                        }
                    ],
                    copied=True,
                )
        with self.assertRaisesRegex(ValueError, "exceed process"):
            delivery.command_report([rows[0] | {"allocated": 1}], copied=True)
        with self.assertRaisesRegex(ValueError, "command batch"):
            delivery.command_report(rows[1:], copied=True)

    def test_boxing_evidence(self):
        """Replay typed array allocation profiles and both sets of matched sessions."""
        self.check_tiered_evidence(HERE.parent / "boxing")

    def check_tiered_evidence(self, root):
        """Replay captures with and without tiering and reject misplaced runtime flags."""
        self.check_session_evidence(root)
        source = HERE.parent / "matrix"
        for arm, baseline in (("before", "control"), ("after", "native")):
            folder = root / arm / "untiered"
            summary = matrix.untiered_summary(folder, source, root / baseline)
            self.assertEqual(summary, read_json(folder / "summary.json"))
            with self.assertRaisesRegex(ValueError, "runtime settings"):
                matrix.retained_summary(folder, source, root / baseline)

    def test_integer_evidence(self):
        """Replay the integer study and reject a counter run pinned to the other SDK."""
        self.check_counter_evidence("integers", delivery.summarize_integers)

    def test_buffer_evidence(self):
        """Replay the row storage study with both matched session revisions."""
        self.check_counter_evidence("buffers", delivery.summarize_buffers)

    def check_counter_evidence(self, study, summarize):
        """Compare counters to the correct control and verify the uninstrumented arms."""
        root = HERE.parent / study
        self.check_session_evidence(root)
        source = HERE.parent / "matrix"
        summary = summarize(root / "sites", source, root / "control")
        self.assertEqual(summary, read_json(root / "sites/summary.json"))
        with self.assertRaisesRegex(ValueError, "pagination inputs"):
            summarize(root / "sites", source, root / "native")

    def test_integer_counter_boundaries(self):
        """Reject missing fields, impossible task counts and excessive byte attribution."""
        changes = (
            ("sdk", "Fields", 0),
            ("sdkSession", "Pending", 10**6),
            ("sdkSession", "Reused", -1),
            ("sdkSession", "Boxing", 0),
            ("sdk", "Provider", 10**9),
            ("csharp", "Boxing", 1),
        )
        self.check_counter_changes(
            "integers", "integers", delivery.integer_report, changes
        )

    def test_buffer_counter_boundaries(self):
        """Reject missing rows, counter leakage to C# and totals beyond the process delta."""
        changes = (
            ("sdkSession", "Rows", 0),
            ("sdk", "Pages", 1),
            ("csharpSession", "Growth", 1),
            ("sdkSession", "Copies", 10**9),
        )
        self.check_counter_changes(
            "buffers", "storage", delivery.buffer_report, changes
        )

    def check_counter_changes(self, study, counters, report, changes):
        """Corrupt one counter in an otherwise valid block and require rejection."""
        root = HERE.parent / study
        data = pagination.read_probe(
            root / "sites", HERE.parent / "matrix", root / "control", study
        )
        for arm, key, value in changes:
            with self.subTest(arm=arm, key=key):
                observations = data["observations"].copy()
                index = next(
                    i for i, row in enumerate(observations) if row["label"] == arm
                )
                row = observations[index]
                observations[index] = {**row, counters: {**row[counters], key: value}}
                with self.assertRaisesRegex(ValueError, "accounting"):
                    report(observations)

    def check_session_evidence(self, root):
        """Replay both revisions under one study and reject a mismatched SDK."""
        source = HERE.parent / "matrix"
        for arm, baseline in (("before", "control"), ("after", "native")):
            folder = root / arm
            summary = matrix.retained_summary(folder, source, root / baseline)
            self.assertEqual(summary, read_json(folder / "summary.json"))
            self.check_page_trials(folder, source, root / baseline)
        with self.assertRaisesRegex(ValueError, "profile inputs"):
            matrix.retained_summary(root / "before", source, root / "native")

    def check_page_trials(self, folder, source, baseline):
        """Recompute all matched comparisons before checking the pooled summary."""
        trials = []
        for name in ("first", "second", "third"):
            trial = delivery.summarize_sessions(folder / name, source, baseline)
            self.assertEqual(trial, read_json(folder / name / "summary.json"))
            trials.append(trial)
        self.assertEqual(
            delivery.session_summary(trials), read_json(folder / "sessions.json")
        )

    def test_tail_rotation_evidence(self):
        """Recompute the balanced and instrumented summaries on the same two revisions."""
        root = HERE.parent / "page-tail"
        source = HERE.parent / "matrix"
        merged = read_json(root / "control/inputs.json")["sdk"]
        for name, count in (("rotation", 216), ("reverse", 216), ("phases", 72)):
            folder = root / "rotation" / ("balanced" if name == "rotation" else name)
            inputs = read_json(folder / "first/inputs.json")
            self.assertEqual(inputs["builds"]["pooled"]["sdk"], merged)
            self.assertEqual("sdkPatch" in inputs, name == "phases")
            result = rotation.summarize(
                folder, source, root / "native", study=f"tail-{name}"
            )
            self.assertEqual(result, read_json(folder / "summary.json"))
            self.assertEqual(result["combined"]["p99Us"]["vsControls"]["pairs"], count)
            self.assertEqual(len(result["byOrder"]), 6)
            self.assertEqual(
                result["originalBatches"]["p99Us"]["vsPooled"]["pairs"], count * 6
            )

    def test_tail_rotation_load_confirmation(self):
        """Pair the same loading sequences at opposite ends of the process schedule."""
        root = HERE.parent / "page-tail"
        result = rotation.paired_passes(
            root / "rotation", HERE.parent / "matrix", root / "native"
        )
        self.assertEqual(result, read_json(root / "rotation/joint.json"))
        for slot in ("first", "second", "third"):
            self.assertEqual(
                result["byLoadPosition"][slot]["p99Us"]["vsControls"]["pairs"], 144
            )
        self.assertEqual(pagination.rotation_index("tail-reverse", "first"), 5)
        self.assertEqual(pagination.rotation_index("tail-reverse", "sixth"), 0)

    def test_tail_rotation_rejects_changed_controls_and_schedule(self):
        """A different clone, wrong load order or repeated cycle invalidates pairing."""
        root = HERE.parent / "page-tail"
        record = pagination.read_probe(
            root / "rotation/balanced/first",
            HERE.parent / "matrix",
            root / "native",
            "tail-rotation",
        )
        rows = record["observations"]
        for edit in (
            {"cloneHash": record["adapters"]["direct"]},
            {"loadOrder": [2, 1, 0]},
            {"orders": record["orders"][:-1]},
            {"observations": [rows[1], *rows[1:]]},
            {"observations": [rows[0] | {"phases": []}, *rows[1:]]},
            {"observations": rows[:-1]},
        ):
            with self.assertRaises(ValueError):
                rotation.checked_rotation(record | edit, 0)

    def test_tail_rotation_reference_uses_both_quantiles(self):
        """The mean of two percentiles differs from a percentile of pooled samples."""
        result = rotation.metrics(
            {
                "pooled": [[1000, 3000]],
                "clone": [[2000, 5000]],
                "direct": [[1000, 4000]],
            }
        )
        self.assertEqual(result["p99Us"]["vsControls"]["pairedRatio"], 1.0)
        self.assertEqual(result["p99Us"]["vsClone"]["pairedRatio"], 0.8)

    def test_tail_rotation_rejects_inconsistent_stage_times(self):
        """Reconcile every SDK duration with its own wall clock before ranking tails."""
        clock = {"setup": [1], "execute": [2], "rows": [3], "finish": [4]}
        sample = {"ticks": [[10], [10], [10], [8]], "phases": [clock] * 3}
        rotation.checked_phases({"observations": [sample]})
        for edit in (
            {"execute": [0], "rows": [5]},
            {"rows": [4]},
            {"setup": [-1], "finish": [6]},
        ):
            changed = sample | {"phases": [clock, clock | edit, clock]}
            with self.assertRaises(ValueError):
                rotation.checked_phases({"observations": [changed]})

    def test_tail_groups_preserve_rounds_and_both_full_pages(self):
        """Two eight-row cursors must contribute to the same within-round statistic."""
        fast = [1000, 2000, 3000, 5000] * 128
        slow = [3000, 8000, 7000, 9000] * 128
        reference = [2000] * 512
        result = pagination.compare_groups(
            {"trial": {"direct": [fast, slow], "csharp": [reference, reference]}},
            {},
            [8, 3, 0, 8],
        )
        self.assertEqual(result["0"]["p50Us"]["direct"]["median"], 5)
        self.assertEqual(result["3"]["p99Us"]["direct"]["median"], 5)
        full = result["8"]["p50Us"]["direct"]
        self.assertEqual(full["median"], 4.5)
        self.assertEqual(full["vsCsharp"]["pairs"], 2)
        self.assertEqual(full["vsCsharp"]["pairedRatio"], 2.25)
        self.assertEqual(result["8"]["p99Us"]["direct"]["median"], 7)

    def test_tail_rejects_wrong_rotation(self):
        """A swapped-order trial cannot be substituted for the original comparison."""
        root = HERE.parent / "page-tail"
        with self.assertRaisesRegex(ValueError, "pagination probe patches"):
            pagination.read_probe(
                root / "swapped/first",
                HERE.parent / "matrix",
                root / "native",
                "tail-cross",
            )

    def test_tail_matrix_evidence(self):
        """Keep the original alerts reproducible alongside the interleaved controls."""
        root = HERE.parent / "page-tail"
        source = HERE.parent / "matrix"
        previous = matrix.replay(HERE.parent / "page-buffer/native", source)
        control = matrix.replay(root / "control", source)
        repeat = matrix.replay(root / "repeat", source)
        matrix.regression_checks(previous, control)
        matrix.regression_checks(control, repeat)
        self.assertEqual(
            read_json(root / "control/inputs.json")["sdk"],
            read_json(root / "repeat/inputs.json")["sdk"],
        )
        for folder in ("development/matrix", "native"):
            candidate = matrix.replay(root / folder, source)
            with self.assertRaises(SystemExit) as failure:
                matrix.regression_checks(control, candidate)
            alerts = str(failure.exception).splitlines()[1:]
            self.assertEqual(
                [line.split(":")[0] for line in alerts],
                ["basket p50Us", "siblings p50Us"],
            )
            matrix.regression_checks(repeat, candidate)
        matrix.regression_checks(previous, matrix.replay(root / "native", source))

    def test_tail_field_evidence(self):
        """Verify both serial profiles on the unmodified merged control's SQL."""
        root = HERE.parent / "page-tail"
        source = HERE.parent / "matrix"
        statements = []
        for folder, study, counters in (
            ("fields", "page-fields", pagination.FIELD_COUNTERS),
            ("stages", "page-tail", pagination.WIRE_COUNTERS),
        ):
            report = pagination.summarize_cost(
                root / folder, source, root / "control", study, counters
            )
            self.assertEqual(report, read_json(root / folder / "summary.json"))
            self.assertEqual(report["combined"]["sdk"]["rows"], 262656)
            statements.append(report["statements"])
        self.assertEqual(*statements)

    def test_tail_comparison_evidence(self):
        """Replay the page and collection workloads against the profiled SDK."""
        root = HERE.parent / "page-tail"
        source = HERE.parent / "matrix"
        merged = read_json(root / "control/inputs.json")["sdk"]
        for folder, study, baseline in (
            ("development/loops", "tail-pair", "development/matrix"),
            ("loops", "tail-pair", "native"),
            ("repeated", "tail-cross", "native"),
            ("swapped", "tail-swapped", "native"),
            ("distinct", "tail-distinct-cross", "native"),
            ("relations", "tail-relations", "native"),
        ):
            path = root / folder
            inputs = read_json(path / "first/inputs.json")
            self.assertEqual(inputs["builds"]["pooled"]["sdk"], merged)
            self.assertEqual("sdkPatch" in inputs, study == "tail-pair")
            self.assertEqual("orderPatch" in inputs, study == "tail-swapped")
            report = pagination.repeated_crossover(path, source, root / baseline, study)
            self.assertEqual(report, read_json(path / "summary.json"))
            if study == "tail-relations":
                self.assertEqual(set(report), {"basket", "siblings"})
            else:
                self.assertEqual(set(report["byRows"]), {"0", "3", "8"})
        sizes = pagination.summarize_sizes(
            root / "sizes", source, root / "native", study="tail-sizes"
        )
        self.assertEqual(sizes, read_json(root / "sizes/summary.json"))

    def test_page_buffer_evidence(self):
        """Check uninstrumented allocation and latency trials against the profiled SDK."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "page-buffer"
        prior = HERE.parent / "page-reader/native"
        current = root / "native"
        matrix.regression_checks(
            matrix.replay(prior, source), matrix.replay(current, source)
        )
        control = read_json(prior / "inputs.json")["sdk"]
        sizes = root / "sizes"
        inputs = read_json(sizes / "first/inputs.json")
        self.assertEqual(inputs["builds"]["merged"]["sdk"], control)
        self.assertNotIn("sdkPatch", inputs)
        result = pagination.summarize_sizes(sizes, source, current, study="page-buffer")
        self.assertEqual(result, read_json(sizes / "summary.json"))
        for alphabet in ("ascii", "multibyte"):
            for size in (8193, 16384, 65527):
                metric = result["combined"][f"{alphabet}-{size}"]["bytes"]["vsMerged"]
                self.assertEqual(metric["pairs"], 36)
                self.assertLess(metric["pairedRatio"], 1)

        for name, study in (
            ("repeated", "buffer-cross"),
            ("distinct", "buffer-distinct-cross"),
        ):
            folder = root / name
            inputs = read_json(folder / "first/inputs.json")
            self.assertEqual(inputs["builds"]["pooled"]["sdk"], control)
            self.assertEqual("distinctPatch" in inputs, name == "distinct")
            self.assertNotIn("sdkPatch", inputs)
            report = pagination.repeated_crossover(folder, source, current, study)
            self.assertEqual(report, read_json(folder / "summary.json"))
            self.assertEqual(len(report["trials"]), 6)

    def test_page_buffer_rejects_old_control(self):
        """The earlier sweep used the same fixture with a different merged SDK."""
        root = HERE.parent / "page-buffer"
        old = read_json(HERE.parent / "page-wire/native/inputs.json")["sdk"]
        with self.assertRaisesRegex(ValueError, "crossover builds"):
            pagination.crossover_observations(
                root / "sizes/first",
                HERE.parent / "matrix",
                root / "native",
                "page-buffer",
                {"merged": old},
            )

    def test_page_reader_evidence(self):
        """Replay the merged matrix and direct reader allocation counters."""
        root = HERE.parent / "page-reader"
        source = HERE.parent / "matrix"
        baseline = root / "native"
        matrix.regression_checks(
            matrix.replay(HERE.parent / "page-sizes/native", source),
            matrix.replay(baseline, source),
        )
        report = pagination.summarize_reader(root / "allocation", source, baseline)
        self.assertEqual(report, read_json(root / "allocation/summary.json"))
        for alphabet in ("ascii", "multibyte"):
            for width in (8192, 8193):
                metric = report["combined"][f"{alphabet}-{width}"]
                self.assertEqual(metric["pagesPerArm"], 3 * 12 * 128)
                self.assertEqual(
                    metric["opens"], 0 if width == 8192 else metric["pagesPerArm"]
                )

    def test_page_reader_rejects_invalid_attribution(self):
        """Reject spurious, missing and physically impossible reader counters."""
        root = HERE.parent / "page-reader"
        rows = pagination.read_probe(
            root / "allocation/first",
            HERE.parent / "matrix",
            root / "native",
            "page-reader",
        )["observations"]
        for arm, width, bad in (
            ("direct", 8192, {"opens": 1, "constructorBytes": 1}),
            ("direct", 8193, {"opens": 0}),
            ("direct", 8193, {"constructorBytes": 0}),
            ("direct", 8193, {"constructorBytes": 10**10}),
            ("csharp", 8193, {"constructorBytes": 1}),
        ):
            altered = rows.copy()
            i = next(
                i
                for i, row in enumerate(rows)
                if row["arm"] == arm and row["width"] == width
            )
            altered[i] = rows[i] | bad
            with (
                self.subTest(arm=arm, width=width, bad=bad),
                self.assertRaisesRegex(ValueError, "stream reader allocation"),
            ):
                pagination.reader_batches(altered)

    def test_text_size_evidence(self):
        """Replay both sides of the large-field regression against the same control."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "page-sizes"
        merged = HERE.parent / "page-wire/native"
        original = HERE.parent / "page-stream/native"
        current = root / "native"
        matrix.regression_checks(
            matrix.replay(merged, source), matrix.replay(current, source)
        )
        for name, baseline in (("before", original), ("after", current)):
            inputs = read_json(root / name / "first/inputs.json")
            self.assertEqual(
                inputs["builds"]["merged"]["sdk"],
                read_json(merged / "inputs.json")["sdk"],
            )
            result = pagination.summarize_sizes(root / name, source, baseline)
            self.assertEqual(result, read_json(root / name / "summary.json"))
            for alphabet in ("ascii", "multibyte"):
                for size in (8193, 16384, 65527):
                    metric = result["combined"][f"{alphabet}-{size}"]["bytes"][
                        "vsMerged"
                    ]
                    self.assertEqual(metric["pairs"], 36)
                    if name == "before":
                        self.assertGreater(metric["pairedRatio"], 1.5)
                    else:
                        self.assertLess(metric["pairedRatio"], 1.1)

    def test_text_size_rejects_corrupt_blocks(self):
        """Reject counter resets, changed widths, missing blocks and reader swaps."""
        root = HERE.parent / "page-sizes"
        data = pagination.read_probe(
            root / "before/first",
            HERE.parent / "matrix",
            HERE.parent / "page-stream/native",
            "page-sizes",
        )
        rows = data["observations"]
        for bad in (
            {"allocated": 0},
            {"elapsed": -1},
            {"round": False},
            {"width": 127},
            {"alphabet": "other"},
            {"arm": "direct"},
        ):
            with (
                self.subTest(bad=bad),
                self.assertRaisesRegex(ValueError, "text allocation block"),
            ):
                pagination.size_batches([rows[0] | bad, *rows[1:]])
        with self.assertRaises(ValueError):
            pagination.size_batches(rows[:-1])

    def test_stream_page_evidence(self):
        """Verify the same candidate and controls in both distributions and timing modes."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "page-stream"
        baseline = root / "native"
        prior = HERE.parent / "page-wire/native"
        matrix.regression_checks(
            matrix.replay(prior, source), matrix.replay(baseline, source)
        )
        control = read_json(prior / "inputs.json")["sdk"]
        for name, tag in (("repeated", "stream"), ("distinct", "stream-distinct")):
            for folder, mode in (("loops", "pair"), ("crossover", "cross")):
                path = root / name / folder
                study = f"{tag}-{mode}"
                inputs = read_json(path / "first/inputs.json")
                self.assertEqual(inputs["builds"]["pooled"]["sdk"], control)
                self.assertEqual("distinctPatch" in inputs, name == "distinct")
                self.assertEqual("sdkPatch" in inputs, mode == "pair")
                report = pagination.repeated_crossover(path, source, baseline, study)
                self.assertEqual(report, read_json(path / "summary.json"))
                self.assertEqual(len(report["trials"]), 3 if mode == "pair" else 6)

    def test_stream_page_rejects_mislabeled_workload(self):
        """Distinct and repeated runs cannot substitute for each other at replay."""
        root = HERE.parent / "page-stream"
        for name, wrong in (
            ("repeated", "stream-distinct-cross"),
            ("distinct", "stream-cross"),
        ):
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(ValueError, "pagination probe patches"),
            ):
                pagination.read_probe(
                    root / name / "crossover/first",
                    HERE.parent / "matrix",
                    root / "native",
                    wrong,
                )

    def test_page_wire_evidence(self):
        """Replay the merged matrix, ID stages and both all-distinct rotations."""
        root = HERE.parent / "page-wire"
        source = HERE.parent / "matrix"
        baseline = root / "native"
        matrix.regression_checks(
            matrix.replay(HERE.parent / "page-fields/native", source),
            matrix.replay(baseline, source),
        )
        wire = pagination.summarize_cost(
            root / "stages", source, baseline, "page-wire", pagination.WIRE_COUNTERS
        )
        self.assertEqual(wire, read_json(root / "stages/summary.json"))
        self.assertEqual(
            wire["statements"],
            read_json(HERE.parent / "page-fields/after/fields/summary.json")[
                "statements"
            ],
        )
        for folder, study in (
            ("loops", "distinct-pair"),
            ("crossover", "distinct-cross"),
        ):
            self.assertEqual(
                pagination.repeated_crossover(root / folder, source, baseline, study),
                read_json(root / folder / "summary.json"),
            )

    def test_page_wire_tail_excludes_counters(self):
        """A count must never push a faster page into the slowest percentile."""
        batch = [{"Execute": 1, "Pending": 0} for _ in range(97)]
        batch.append({"Execute": 90, "Pending": 8})
        # Two calls tie at the actual p99 threshold.
        batch.extend([{"Execute": 95, "Pending": 0}] * 2)
        self.assertEqual(
            pagination.slow_pages([batch], ("Execute",)),
            {"calls": 2, "meanUs": {"Execute": 0.095}},
        )

    def test_page_wire_rejects_misattributed_work(self):
        """Empty pages and typed getters cannot record SDK wire work."""
        counters = pagination.WIRE_COUNTERS
        sample = dict.fromkeys(counters, 0) | {"Execute": 1}
        for label, cursor, invalid in (
            ("sdk", 1024, {"Prepare": 1}),
            ("sdk", 512, {"Getter": 1}),
            ("sdk", 1021, {"Pending": 4}),
            ("generated", 512, {"Transfer": 1}),
            ("csharp", 0, {"Pending": 1}),
        ):
            self.assertFalse(
                pagination.valid_cost_sample(
                    sample | invalid, counters, pagination.CURSORS.index(cursor), label
                )
            )

    def test_page_fields_evidence(self):
        """Check unchanged SQL and replay whole-page, row, field and allocation evidence."""
        root = HERE.parent / "page-fields"
        source = HERE.parent / "matrix"
        prior = root / "control"
        candidate = root / "native"
        matrix.regression_checks(
            matrix.replay(prior, source), matrix.replay(candidate, source)
        )
        statements = None
        for side, baseline in (("before", prior), ("after", candidate)):
            for phase, counters in (
                ("cost", pagination.COST_PHASES),
                ("finish", pagination.FINISH_PHASES),
                ("fields", pagination.FIELD_COUNTERS),
            ):
                folder = root / side / phase
                result = pagination.summarize_cost(
                    folder, source, baseline, "page-" + phase, counters
                )
                self.assertEqual(result, read_json(folder / "summary.json"))
                if statements is None:
                    statements = result["statements"]
                self.assertEqual(statements, result["statements"])
        self.check_page_trials(root / "sessions", source, candidate)
        for folder, study in (("loops", "field-pair"), ("crossover", "field-cross")):
            self.assertEqual(
                pagination.repeated_crossover(root / folder, source, candidate, study),
                read_json(root / folder / "summary.json"),
            )

    def test_page_fields_rejects_impossible_counts(self):
        """Empty pages have no work, and the first row cannot reuse a prior tenant."""
        root = HERE.parent / "page-fields"
        data = pagination.read_probe(
            root / "after/fields/first",
            HERE.parent / "matrix",
            root / "native",
            "page-fields",
        )
        batch = data["observations"][0]
        for cursor, bad in (
            (1024, {"Id": 1}),
            (512, {"Shared": 8}),
            (1021, {"Pending": 10}),
            (0, {"IdBytes": -1}),
            (0, {"Tenant": True}),
        ):
            samples = batch["samples"].copy()
            index = pagination.CURSORS.index(cursor)
            samples[index] = samples[index] | bad
            with self.assertRaisesRegex(ValueError, "page cost batch"):
                pagination.cost_batches(
                    data | {"observations": [batch | {"samples": samples}]},
                    pagination.FIELD_COUNTERS,
                )

    def test_page_return_evidence(self):
        """Replay preview and published return paths, allocation and timing on pinned builds."""
        root = HERE.parent / "return-path"
        source = HERE.parent / "matrix"
        prior = HERE.parent / "page-project/native"
        candidate = root / "native"
        matrix.regression_checks(
            matrix.replay(prior, source), matrix.replay(candidate, source)
        )
        for name, baseline, study in (
            ("before", prior, "return-path"),
            ("after", candidate, "return-path"),
            ("allocation", candidate, "return-alloc"),
            ("crossover", candidate, "return-cross"),
            ("direct", candidate, "return-direct"),
            ("direct-crossover", candidate, "return-direct-cross"),
        ):
            self.assertEqual(
                delivery.summarize_returns(root / name, source, baseline, study),
                read_json(root / name / "summary.json"),
            )
        self.check_page_trials(root / "sessions", source, candidate)

    def test_page_return_and_page_fields_reject_instrumented_controls(self):
        """A valid client patch cannot hide an extra SDK timing patch."""
        root = HERE.parent
        for study, report_dir, group in (
            ("return-alloc", "return-path", "allocation"),
            ("field-cross", "page-fields", "crossover"),
        ):
            archive = root / report_dir / group / "first"
            with self.subTest(study=study), TemporaryDirectory() as temporary:
                folder = Path(temporary)
                dump(
                    folder / "inputs.json",
                    read_json(archive / "inputs.json") | {"sdkPatch": "a" * 64},
                )
                with self.assertRaisesRegex(ValueError, "pagination probe patches"):
                    pagination.read_probe(
                        folder, root / "matrix", root / report_dir / "native", study
                    )

    def test_page_return_rejects_missing_or_impossible_intervals(self):
        """Markers must match the wrapper and fit inside the corresponding call."""
        root = HERE.parent
        data = pagination.read_probe(
            root / "return-path/after/first",
            root / "matrix",
            root / "return-path/native",
            "return-path",
        )
        rows = data["observations"]
        task, forward = rows[:2]
        sample, *rest = task["samples"]
        for invalid in (
            sample | {"Completion": task["ticks"][0] + 1},
            sample | {"Caller": -1},
            sample | {"CallerHop": 1},
            {k: v for k, v in sample.items() if k != "CompletionHop"},
        ):
            with self.assertRaisesRegex(ValueError, "return markers"):
                delivery.return_samples(
                    [task | {"samples": [invalid, *rest]}, *rows[1:]]
                )
        with self.assertRaisesRegex(ValueError, "return samples"):
            delivery.return_samples([task | {"samples": rest}, *rows[1:]])
        forward["samples"][0]["CallerHop"] = True
        with self.assertRaisesRegex(ValueError, "return markers"):
            delivery.return_samples(rows)

    def test_page_projection_evidence(self):
        """Replay projection clocks, the uninstrumented crossover and all native results."""
        root = HERE.parent / "page-project"
        source = HERE.parent / "matrix"
        prior = HERE.parent / "page-finish/native"
        candidate = root / "native"
        matrix.regression_checks(
            matrix.replay(prior, source), matrix.replay(candidate, source)
        )
        for name, baseline, study in (
            ("before", prior, "project-base"),
            ("after", candidate, "project-pair"),
        ):
            self.assertEqual(
                pagination.summarize_projection(root / name, source, baseline, study),
                read_json(root / name / "summary.json"),
            )
        self.assertEqual(
            pagination.repeated_crossover(
                root / "crossover", source, candidate, "project-cross"
            ),
            read_json(root / "crossover/summary.json"),
        )
        self.check_page_trials(root / "sessions", source, candidate)

    def test_page_projection_rejects_broken_markers(self):
        """Reject impossible durations, incomplete phases and invented C# timings."""
        root = HERE.parent
        data = pagination.read_probe(
            root / "page-project/before/first",
            root / "matrix",
            root / "page-finish/native",
            "project-base",
        )
        rows = data["observations"]
        first = rows[0]
        sample, *rest = first["stages"]
        for bad in (
            sample | {"Validate": True},
            sample | {"Clear": -1},
            sample | {"Build": first["ticks"][0] + 1},
            {key: value for key, value in sample.items() if key != "Return"},
        ):
            with self.assertRaisesRegex(ValueError, "projection markers"):
                pagination.projection_batches(
                    [first | {"stages": [bad, *rest]}, *rows[1:]],
                    pagination.FINISH_CONTROLS,
                )
        next(row for row in rows if row["arm"] == "csharp")["stages"] = []
        with self.assertRaisesRegex(ValueError, "C# baseline"):
            pagination.projection_batches(rows, pagination.FINISH_CONTROLS)

    def test_page_finish_evidence(self):
        """Prove the row-loop change used identical SQL and replay all measurements."""
        root = HERE.parent / "page-finish"
        source = HERE.parent / "matrix"
        prior = HERE.parent / "page-cost/native"
        candidate = root / "native"
        matrix.regression_checks(
            matrix.replay(prior, source), matrix.replay(candidate, source)
        )
        before = pagination.summarize_finish(root / "before", source, prior)
        after = pagination.summarize_finish(root / "after", source, candidate)
        self.assertEqual(before, read_json(root / "before/summary.json"))
        self.assertEqual(after, read_json(root / "after/summary.json"))
        self.assertEqual(before["statements"], after["statements"])
        self.check_page_trials(root / "sessions", source, candidate)
        self.assertEqual(
            pagination.summarize_finish_cross(root / "crossover", source, candidate),
            read_json(root / "crossover/summary.json"),
        )
        self.assertEqual(
            pagination.summarize_loop_pair(root / "loops", source, candidate),
            read_json(root / "loops/summary.json"),
        )

    def test_page_finish_rejects_missing_loop_time(self):
        """A zero duration on a populated cursor cannot represent a complete loop."""
        root = HERE.parent
        data = pagination.read_probe(
            root / "page-finish/loops/first",
            root / "matrix",
            root / "page-finish/native",
            "loop-pair",
        )
        data["observations"][0]["ticks"][0] = 0
        with self.assertRaisesRegex(ValueError, "crossover batch"):
            pagination.checked_crossover(
                data["observations"], pagination.FINISH_CONTROLS, row_loop=True
            )

    def test_page_finish_rejects_invalid_intervals(self):
        """A sub-tick phase is legal, but incomplete or reversed clocks are not."""
        root = HERE.parent
        data = pagination.read_probe(
            root / "page-finish/before/first",
            root / "matrix",
            root / "page-cost/native",
            "page-finish",
        )
        first = data["observations"][0]
        sample, *rest = first["samples"]
        for bad in (
            sample | {"Close": -1},
            sample | {"Rows": True},
            {key: val for key, val in sample.items() if key != "Release"},
            dict.fromkeys(sample, 0),
        ):
            batch = first | {"samples": [bad, *rest]}
            with self.assertRaisesRegex(ValueError, "page cost batch"):
                pagination.cost_batches(
                    data | {"observations": [batch]}, pagination.FINISH_PHASES
                )

    def test_page_cost_evidence(self):
        """Check the unchanged decoder SQL and isolate the final query change."""
        root = HERE.parent / "page-cost"
        source = HERE.parent / "matrix"
        prior = HERE.parent / "pool-read/native"
        original = pagination.summarize_page_cost(root / "before", source, prior)
        self.assertEqual(original, read_json(root / "before/summary.json"))
        for folder, replay in (
            (root / "decoder", pagination.summarize_decode_cross),
            (root / "terminal", pagination.summarize_page_cross),
            (root, pagination.summarize_fold_cross),
        ):
            candidate = folder / "native"
            profile = pagination.summarize_page_cost(
                folder / "after", source, candidate
            )
            self.assertEqual(profile, read_json(folder / "after/summary.json"))
            self.check_page_trials(folder / "sessions", source, candidate)
            self.assertEqual(
                replay(folder / "crossover", source, candidate),
                read_json(folder / "crossover/summary.json"),
            )
            for label in ("csharp", "flat"):
                self.assertEqual(
                    original["statements"][label], profile["statements"][label]
                )
            if folder == root / "decoder":
                self.assertEqual(original["statements"], profile["statements"])
                continue
            self.assertNotEqual(
                original["statements"]["sdk"], profile["statements"]["sdk"]
            )
            for trial in profile["trials"].values():
                for plan in trial["plans"]["generated"].values():
                    operations = [node["operation"] for node in plan["nodes"]]
                    self.assertEqual(operations[0], "Limit")
                    self.assertEqual(
                        "Subquery Scan" in operations, folder == root / "terminal"
                    )
                    self.assertFalse(plan["sort"])

    def test_fold_confirmation_requires_independent_trials(self):
        """A repeated capture or a different build cannot stand in for confirmation."""
        names = pagination.probe_trials("fold-cross")
        self.assertEqual(len(names), 6)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in names:
                folder = root / name
                folder.mkdir()
                dump(
                    folder / "inputs.json",
                    {"client": "c", "adapter": "a", "trial": name},
                )
            self.assertEqual(tuple(pagination.repeated_probe(root, names)), names)
            for mismatch in ({"trial": names[0]}, {"adapter": "changed"}):
                dump(
                    folder / "inputs.json",
                    {"client": "c", "adapter": "a", "trial": name} | mismatch,
                )
                with self.assertRaisesRegex(ValueError, "independent trials"):
                    pagination.repeated_probe(root, names)

    def test_page_cost_rejects_invalid_comparisons(self):
        """Reject substituted SQL, reordered arms and malformed call intervals."""
        root = HERE.parent
        data = pagination.read_probe(
            root / "page-cost/before/first",
            root / "matrix",
            root / "pool-read/native",
            "page-cost",
        )
        statements = data["statements"]
        with self.assertRaisesRegex(ValueError, "statements"):
            pagination.cost_batches(
                data | {"statements": statements | {"generated": statements["flat"]}}
            )
        first = data["observations"][0]
        sample, *rest = first["samples"]
        for batch in (
            first | {"label": "generated"},
            first | {"samples": rest},
            first | {"samples": [sample | {"Execute": 0}, *rest]},
            first | {"samples": [sample | {"Finish": -1}, *rest]},
            first | {"samples": [sample | {"Other": 1}, *rest]},
        ):
            with self.assertRaisesRegex(ValueError, "page cost batch"):
                pagination.cost_batches(data | {"observations": [batch]})

    def test_page_cost_tail_follows_whole_calls(self):
        """The slowest finish alone need not be in the whole-page tail."""
        slow = {"Setup": 1000, "Execute": 10000, "Finish": 1000}
        fast = {"Setup": 1000, "Execute": 1000, "Finish": 5000}
        result = pagination.slow_pages([[fast, slow]])
        self.assertEqual(result["calls"], 1)
        self.assertEqual(result["meanUs"], {"Setup": 1, "Execute": 10, "Finish": 1})

    def test_pool_read_evidence(self):
        """Replay phase, reset, native and crossover evidence against the exact SDK."""
        root = HERE.parent / "pool-read"
        source = HERE.parent / "matrix"
        for revision, runs in (("control", "before"), ("native", "after")):
            self.check_page_trials(root / runs, source, root / revision)
            socket = root / runs / "socket"
            self.assertEqual(
                delivery.summarize(socket, source, root / revision),
                read_json(socket / "summary.json"),
            )
        for folder, revision, summarize in (
            ("sites", "control", delivery.summarize_pool_read),
            ("crossover", "native", pagination.summarize_pool_cross),
        ):
            self.assertEqual(
                summarize(root / folder, source, root / revision),
                read_json(root / folder / "summary.json"),
            )
        with self.assertRaisesRegex(ValueError, "pagination inputs"):
            delivery.summarize_pool_read(root / "sites", source, root / "native")

    def test_pool_read_counters(self):
        """Reject a missing disposal, negative time, absent execution or excess allocation."""
        root = HERE.parent / "pool-read"
        observations = pagination.read_probe(
            root / "sites/first", HERE.parent / "matrix", root / "control", "pool-read"
        )["observations"]
        first = observations[0]
        sample, *rest = first["samples"]
        for invalid in (
            {k: v for k, v in sample.items() if k != "Close"},
            sample | {"Create": -1},
            sample | {"Execute": 0},
            sample | {"CommandBytes": first["allocated"] + 1},
        ):
            with (
                self.subTest(invalid=invalid),
                self.assertRaisesRegex(ValueError, "pool sample|exceed process"),
            ):
                delivery.pool_batches([first | {"samples": [invalid, *rest]}])
        with self.assertRaisesRegex(ValueError, "pool sample count"):
            delivery.pool_batches([first | {"samples": rest}])

    def test_retained_driver_identity(self):
        """Reject a pooled or modified session driver even when the marker patch matches."""
        root = HERE.parent / "retained"
        source = HERE.parent / "matrix"
        captures = {
            label: read_json(root / "before" / f"{label}.json")
            for label in matrix.READERS
        }
        captures["sdk"].pop("sessionPatch")
        with self.assertRaisesRegex(ValueError, "session driver"):
            list(
                matrix.checked_pages(
                    captures,
                    source,
                    matrix.replay(root / "control", source),
                    captures["sdk"]["sdk"],
                    "retained",
                )
            )

    def test_retained_state_attribution(self):
        """Use the allocated state machine, independent of the frame that happens to sample it."""
        self.assertEqual(
            matrix.retained_group(
                "AsyncStateMachineBox`1[Header[],Cohesive.Adapters.Postgres.PostgresQueryRowsReader+<ReadTypedAsync>d__42]"
            ),
            "ReadTypedAsync",
        )
        self.assertEqual(
            matrix.retained_group(
                "AsyncStateMachineBox`1[System.Boolean,Npgsql.NpgsqlDataReader+<NextResult>d__8]"
            ),
            "providerAsync",
        )

    def test_typed_sessions(self):
        """Verify all matched session builds and recompute the cross-trial ratios."""
        root = HERE.parent / "socket"
        source = HERE.parent / "matrix"
        trials = []
        for name in ("first", "second", "third"):
            trial = delivery.summarize_sessions(root / name, source, root / "native")
            self.assertEqual(trial, read_json(root / name / "summary.json"))
            trials.append(trial)
        summary = delivery.session_summary(trials)
        self.assertEqual(summary, read_json(root / "sessions.json"))
        self.assertLess(summary["bytes"]["sdkSession"], summary["bytes"]["sdk"])
        self.assertRaisesRegex(
            ValueError,
            "session comparison",
            delivery.session_report,
            [{"round": 0, "cycle": 0, "label": "sdk", "ticks": [], "allocated": 1}],
        )

    def test_decoder_crossover(self):
        """Require all three production adapters and every balanced round."""
        root = HERE.parent / "decoder"
        folder = root / "crossover"
        result = pagination.summarize_crossover(
            folder, HERE.parent / "matrix", root / "native"
        )
        self.assertEqual(result, read_json(folder / "summary.json"))
        for key in ("p50Us", "p99Us"):
            self.assertEqual(
                result[key]["direct"]["vsReuse"]["pairs"], 3 * matrix.ROUNDS
            )
        with self.assertRaisesRegex(ValueError, "crossover batch"):
            pagination.checked_crossover(
                [{"round": 0, "arm": "copy", "ticks": [1] * matrix.COUNT}],
                pagination.CONTROLS,
            )

    def test_decoder_timing_profiles(self):
        """Replay the three rotated comparisons against the exact pre-change revision."""
        root = HERE.parent / "decoder"
        for name in ("probe1", "probe2", "probe3"):
            folder = root / name
            result = pagination.summarize_decoder(
                folder, HERE.parent / "matrix", root / "control"
            )
            self.assertEqual(result, read_json(folder / "summary.json"))
            self.assertLess(
                result["Direct"]["fullDecodeP50Us"]["median"],
                result["Reuse"]["fullDecodeP50Us"]["median"],
            )
        with self.assertRaisesRegex(ValueError, "inputs"):
            pagination.summarize_decoder(
                root / "probe1", HERE.parent / "matrix", root / "native"
            )

    def test_decoder_rejects_invalid_timings(self):
        """Reject missing stages, impossible durations and changes to the paired schedule."""
        first = {
            "round": 0,
            "page": 0,
            "arm": "Copy",
            "total": 95,
            "execute": 70,
            "decode": 3,
        }
        for change in (
            {"page": 1},
            {"arm": "Reuse"},
            {"decode": 0},
            {"execute": 0},
            {"total": 72},
        ):
            with (
                self.subTest(change=change),
                self.assertRaisesRegex(ValueError, "decoder sample"),
            ):
                pagination.decoder_report([{**first, **change}])

    def test_decoder_matrix(self):
        """The latency change must retain the previous saving relative to the copying reader."""
        root = HERE.parent / "decoder"
        source = HERE.parent / "matrix"
        copy = matrix.replay(HERE.parent / "strings/control", source)
        control = matrix.replay(root / "control", source)
        for name in ("native", "repeat"):
            trial = matrix.replay(root / name, source)
            self.assertEqual(trial["runtime"], control["runtime"])
            self.assertEqual(trial["strategies"], control["strategies"])
            self.assertLess(
                trial["cases"]["page"]["bytes"]["sdk"],
                copy["cases"]["page"]["bytes"]["sdk"],
            )
            self.assertLess(
                trial["cases"]["page"]["bytes"]["sdk"],
                control["cases"]["page"]["bytes"]["sdk"] * 1.01,
            )
        after = root / "after"
        self.assertEqual(
            matrix.materialization_summary(after, source, root / "native"),
            read_json(after / "summary.json"),
        )
        strings = [
            site["site"]
            for site in read_json(after / "sdk.json")["sites"]
            if site["type"] == "System.String"
        ]
        self.assertTrue(any("PgReader+<GetTextReader>" in site for site in strings))
        self.assertFalse(
            any(
                "PostgresNpgsqlBoundedResult+<ReadTextAsync>" in site
                for site in strings
            )
        )

    def test_buffered_text_profiles(self):
        """Verify that the bounded copy disappears while Npgsql still decodes the field."""
        root = HERE.parent / "strings"
        self.check_page_allocations(root)
        source = HERE.parent / "matrix"
        for name, baseline in (("before", "control"), ("after", "native")):
            folder = root / name
            summary = matrix.materialization_summary(folder, source, root / baseline)
            self.assertEqual(summary, read_json(folder / "summary.json"))
            strings = [
                site["site"]
                for site in read_json(folder / "sdk.json")["sites"]
                if site["type"] == "System.String"
            ]
            self.assertTrue(any("PgReader+<GetTextReader>" in site for site in strings))
            self.assertEqual(
                any(
                    "PostgresNpgsqlBoundedResult+<ReadTextAsync>" in site
                    for site in strings
                ),
                name == "before",
            )

    def test_scalar_native_trials(self):
        """Verify matched strategies, lower page traffic and disappearance of reader tasks."""
        root = HERE.parent / "scalars"
        self.check_page_allocations(root)
        source = HERE.parent / "matrix"
        for folder, baseline, expected in (
            (HERE.parent / "materialization/after", "control", True),
            (root / "after", "native", False),
        ):
            summary = matrix.materialization_summary(folder, source, root / baseline)
            self.assertEqual(summary, read_json(folder / "summary.json"))
            sites = read_json(folder / "sdk.json")["sites"]
            tasks = [
                site
                for site in sites
                if site["type"] == "System.Threading.Tasks.Task`1[System.IO.TextReader]"
            ]
            self.assertEqual(bool(tasks), expected)

    def test_materialization_profiles(self):
        """Reconcile paired process counters and verify that direct rows bypass observations."""
        root = HERE.parent / "materialization"
        source = HERE.parent / "matrix"
        for name, baseline in (("before", "control"), ("after", "native")):
            folder = root / name
            summary = matrix.materialization_summary(folder, source, root / baseline)
            self.assertEqual(summary, read_json(folder / "summary.json"))
            self.assertEqual(
                summary["csharp"]["sampledBytesPerPage"]["observations"], 0
            )
            self.assertEqual(
                summary["sdk"]["sampledBytesPerPage"]["observations"] > 0,
                name == "before",
            )
            self.assertAlmostEqual(
                summary["extraBytesPerPage"],
                summary["sdk"]["bytesPerPage"] - summary["csharp"]["bytesPerPage"],
            )
        with self.assertRaisesRegex(ValueError, "profile inputs"):
            matrix.materialization_summary(root / "before", source, root / "native")

    def test_materialization_rejects_mixed_readers_and_mismatched_counters(self):
        """Reject swapped labels, mismatched builds, changed cursors and incomplete samples."""
        root = HERE.parent / "materialization"
        source = HERE.parent / "matrix"
        reference = matrix.replay(root / "control", source)
        captures = {
            label: read_json(root / "before" / f"{label}.json")
            for label in matrix.READERS
        }
        sdk = captures["sdk"]
        for change, error in (
            ({"reader": "csharp"}, "workload"),
            ({"cursors": [0, 512, 1021, 1024]}, "workload"),
            ({"adapter": "0" * 64}, "builds"),
            ({"allocated": 2 * sdk["allocated"]}, "traffic"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                matrix.page_traffic(
                    {**captures, "sdk": {**sdk, **change}},
                    source,
                    reference,
                    sdk["sdk"],
                )

    def test_materialization_native_trials(self):
        """Compare per-cursor timing and per-page allocation against the unmodified SDK."""
        root = HERE.parent / "materialization"
        source = HERE.parent / "matrix"
        original = matrix.replay(root / "control", source)
        self.assertFalse(original["strategies"]["page"])
        for name in ("control", "native", "repeat"):
            self.assertEqual(
                pagination.native_pages(root / name),
                read_json(root / name / "pages.json"),
            )
        for name in ("native", "repeat"):
            result = matrix.replay(root / name, source)
            self.assertEqual(result["runtime"], original["runtime"])
            self.assertTrue(result["strategies"]["page"])
            self.assertLess(
                result["cases"]["page"]["bytes"]["pairedRatio"],
                original["cases"]["page"]["bytes"]["pairedRatio"],
            )

    def test_pagination_profiles(self):
        """Check the compiler changed exactly the order clause and the fast plan stops at eight."""
        import gzip
        import json

        source = HERE.parent / "matrix"
        root = HERE.parent / "pagination"
        statements = {}
        for name, timed, placement in (
            ("before", "control", "first"),
            ("after", "native", "last"),
        ):
            folder = root / name
            summary = pagination.summarize(folder, source, root / timed)
            self.assertEqual(summary, read_json(folder / "summary.json"))
            self.assertEqual(summary["sdkOrder"], placement)
            data = json.loads(gzip.decompress((folder / "page.json.gz").read_bytes()))
            statements[name] = data["statements"]
            plans = summary["plans"]
            for cursor, matches in (("0", 1024), ("512", 512)):
                self.assertEqual(plans["first"][cursor]["rows"], matches)
                self.assertTrue(plans["first"][cursor]["sort"])
                self.assertEqual(plans["last"][cursor], plans["csharp"][cursor])
                self.assertFalse(plans["last"][cursor]["sort"])
                self.assertEqual(plans["last"][cursor]["rows"], 8)
        for label in ("csharp", "first", "last"):
            self.assertEqual(statements["before"][label], statements["after"][label])

    def test_pagination_rejects_confounded_or_incomplete_replays(self):
        """Detect changed SQL beyond null placement, duplicate plans and missing samples."""
        import gzip
        import json

        path = HERE.parent / "pagination/before/page.json.gz"
        data = json.loads(gzip.decompress(path.read_bytes()))
        sql = data["statements"]
        with self.assertRaisesRegex(ValueError, "null placement"):
            pagination.report(
                {**data, "statements": {**sql, "last": sql["last"] + " OFFSET 1"}}
            )
        with self.assertRaisesRegex(ValueError, "plan identity"):
            pagination.plan_summary([*data["plans"], data["plans"][0]])
        with self.assertRaisesRegex(ValueError, "Incomplete page plans"):
            pagination.plan_summary(data["plans"][1:])
        data["observations"][0]["ticks"].pop()
        with self.assertRaisesRegex(ValueError, "page batch"):
            pagination.report(data)

    def test_pagination_native_trials(self):
        """Recompute the matrix and compare page ratios with the fresh control."""
        source = HERE.parent / "matrix"
        root = HERE.parent / "pagination"
        for name in ("control", "native", "repeat"):
            self.assertEqual(
                pagination.native_pages(root / name),
                read_json(root / name / "pages.json"),
            )
        control = matrix.replay(root / "control", source)
        for name in ("native", "repeat"):
            current = matrix.replay(root / name, source)
            self.assertEqual(current["strategies"], control["strategies"])
            self.assertEqual(current["runtime"], control["runtime"])
            self.assertLess(
                current["cases"]["page"]["p50Us"]["pairedRatio"],
                control["cases"]["page"]["p50Us"]["pairedRatio"],
            )

    def test_relative_regressions(self):
        """Only repeated relative slowdowns trip the gate, including lower throughput."""
        from copy import deepcopy

        native = read_json(HERE.parent / "matrix-results/summary.json")
        changed = deepcopy(native)
        for metric in ("bytes", "p50Us", "p99Us"):
            item = changed["cases"]["transaction"][metric]
            item["trials"] = [item["pairedRatio"] * factor for factor in (1, 2, 2)]
            matrix.regression_checks(native, changed)
            item["trials"][0] *= 2
            with self.assertRaisesRegex(SystemExit, f"transaction {metric}"):
                matrix.regression_checks(native, changed)
            item["trials"] = [item["pairedRatio"]] * 3

        changed["runtime"]["postgres"] = "different"
        with self.assertRaisesRegex(ValueError, "runtime"):
            matrix.regression_checks(native, changed)
        http = read_json(HERE.parent / "pooling/native/summary.json")
        changed = deepcopy(http)
        changed["32"]["leasedVsConventional"]["requestsPerSecond"]["trials"] = [0.5] * 3
        with self.assertRaisesRegex(
            SystemExit, "leasedVsConventional requestsPerSecond"
        ):
            matrix.regression_checks(http, changed, http=True)

    def test_principal_allocation_evidence(self):
        """Reject control drift or identical SDK builds before comparing allocations."""
        folder = HERE.parent / "allocation/principal"
        PROFILES.principal(folder)
        with TemporaryDirectory() as temp:
            for name in (APP, CORE, ASP_NET):
                with self.subTest(name=name):
                    inputs = read_json(folder / "inputs.json")
                    files = inputs["changed"]
                    files["flow"][name] = (
                        "changed" if name == APP else files["deferred"][name]
                    )
                    dump(Path(temp) / "inputs.json", inputs)
                    with self.assertRaisesRegex(ValueError, "principal build"):
                        PROFILES.principal(Path(temp))

    def test_rebound_allocation_evidence(self):
        """Replay native timings and tracing against the same verified SDK pair."""
        folder = HERE.parent / "allocation/rebind"
        PROFILES.rebind(folder)
        with TemporaryDirectory() as temp:
            copy = Path(temp)
            (copy / "serial").symlink_to(folder / "serial", target_is_directory=True)
            dump(copy / "inputs.json", {})
            with self.assertRaisesRegex(ValueError, "allocation sources"):
                PROFILES.rebind(copy)

    def test_allocation_ticks_require_coverage(self):
        """Reject a missing marker protocol or undercount even when all sites are named."""
        study = concurrent_studies(Comparison.ALLOCATION)["traces"]
        site = {
            "site": "Cohesive.Prelude.AmbientOperationContextAccessor.Push",
            "type": "Scope",
            "samples": 1,
            "weight": 100000,
        }
        data = {
            "observations": [
                {
                    "label": label,
                    "start": {"allocated": 0},
                    "end": {"allocated": 100000},
                }
                for label in study.labels
            ]
        }
        with TemporaryDirectory() as temp:
            root = Path(temp)
            web = {
                **site,
                "site": "Microsoft.AspNetCore.Http.DefaultHttpContext.get_User",
                "weight": 30000,
            }
            scope = {**site, "weight": 70000}
            dump(
                root / "first-sites.json",
                {label: [scope, web] for label in study.labels},
            )
            with self.assertRaisesRegex(ValueError, "marked allocation"):
                load.allocation_groups(root, {"first": data}, study)
            data["eventPipe"] = "allocations"
            groups = load.allocation_groups(root, {"first": data}, study)
            traffic = groups["first"]["leased"]["sampledBySite"]
            self.assertEqual(70000 / study.load.count, traffic["requestContext"])
            self.assertEqual(30000 / study.load.count, traffic["aspNetCore"])
            data["observations"][0]["end"]["allocated"] = 200000
            with self.assertRaisesRegex(ValueError, "cover"):
                load.allocation_groups(root, {"first": data}, study)

    def test_dispatch_schema(self):
        """Named rows survive key reordering and reject missing or misspelled fields."""
        old = [0, 10, 45, 5, 20, 50, 2, 4, 15000, 3, 6]
        row = {
            "write": 6,
            "start": 0,
            "serverGc": 15000,
            "age": 2,
            "pending": 4,
            "service": 50,
            "client": 10,
            "writeToPipe": 45,
            "tcpInfo": 5,
            "dispatch": 20,
            "clientGc": 3,
        }
        self.assertEqual(decode(dispatch.Stage, old), decode(dispatch.Stage, row))
        self.assertEqual(80, decode(dispatch.Stage, row).entry)
        batch = {"label": "leased", "stages": [row]}
        dispatch.check_batch(batch, DISPATCH["profile"], version=2)
        with self.assertRaisesRegex(ValueError, "manifest version"):
            dispatch.check_batch(batch, DISPATCH["profile"], version=1)
        self.assertEqual(45, decode(dispatch.Stage, row).write_to_pipe)
        for bad in (
            {**row, "server_gc": 1},
            {**row, "write": True},
            {**row, "client": 1.5},
        ):
            with self.assertRaisesRegex(ValueError, "fields"):
                decode(dispatch.Stage, bad)
        row["unknown"] = row.pop("write")
        with self.assertRaisesRegex(ValueError, "fields"):
            decode(dispatch.Stage, row)
        with self.assertRaisesRegex(ValueError, "fields"):
            decode(dispatch.Stage, old[:-1])

    def test_route_endpoints(self):
        """Route a named database endpoint without splitting quoted option values."""
        from unittest.mock import patch

        db = Database(43117, "Password='masked;value';Username=postgres")
        with (
            patch("cohesive_evals.order_details.placement.capture"),
            patch(
                "cohesive_evals.order_details.placement.address",
                return_value="172.18.0.3",
            ),
        ):
            direct = Linux("app", "direct", {"leased": 46322})
            forwarded = Linux("app", "forwarded", {"leased": 46322})
            self.assertEqual(
                "Host=172.18.0.3;Port=5432;" + db.options,
                direct.connection("leased", db, "pg"),
            )
            self.assertEqual(
                "Host=host.docker.internal;Port=43117;" + db.options,
                forwarded.connection("leased", db, "pg"),
            )
            self.assertEqual("http://127.0.0.1:46322/", direct.url("leased", None))

    def test_dispatch_replay_reads_once(self):
        """Compute both baseline ratios and the intervention from one read per trial."""
        import gzip
        from unittest.mock import patch

        folder = HERE.parent / "dispatch/native"
        study = DISPATCH["native"]
        hosts = PROFILES.verified_hosts(HERE.parent / "burst/serial", study, folder)
        with patch.object(gzip, "open", wraps=gzip.open) as reads:
            reports = profiles.reports(folder, hosts, study, "direct", set())
        self.assertEqual(len(TRIALS), reads.call_count)
        self.assertEqual(read_json(folder / "summary.json"), reports["summary"])

    def test_dispatch_timeline(self):
        """Require another request to observe a server pause during a slow entry."""
        batch = {
            "concurrency": 2,
            "elapsed": 20000,
            "ticks": [2800, 2500],
            "stages": [
                [0, 50, 2400, 10, 40, 100, 3, 1, 0, 0, 20],
                [0, 10, 20, 5, 20, 2200, 0, 0, 15000, 0, 10],
            ],
        }
        points = list(dispatch.samples(batch))
        self.assertEqual(
            [(points[0], True, False)],
            list(dispatch.coincident(batch, points, 1_000_000)),
        )
        summary = dispatch.describe(points[:1], 1_000_000)
        self.assertEqual(2380, summary["afterWriteUs"])
        self.assertEqual(200, summary["meanUs"]["delivery"])
        batch["stages"][1][8] = 0
        batch["stages"][0][8] = 15000
        points = list(dispatch.samples(batch))
        self.assertEqual(
            [(points[0], False, False)],
            list(dispatch.coincident(batch, points, 1_000_000)),
        )
        batch["concurrency"] = 1
        with self.assertRaisesRegex(ValueError, "timeline"):
            list(dispatch.samples(batch))
        batch["concurrency"] = 2
        batch["ticks"][0] = 2400
        with self.assertRaisesRegex(ValueError, "timeline"):
            list(dispatch.samples(batch))

    def assert_bad_counter(self, data, workload, position, label):
        """Require exactly one invalid counter at the recorded one-based batch position."""
        rejected = []
        for number, batch in enumerate(data["observations"], 1):
            try:
                load.metrics(batch, data["frequency"], workload)
            except ValueError as error:
                rejected.append((number, str(error)))
        self.assertEqual(
            [(position, f"Non-increasing allocation counter for {label}")], rejected
        )

    def test_rejected_principal_trial(self):
        """Reproduce the invalid counter for each excluded principal trial."""
        import gzip
        import json

        root = HERE.parent / "allocation/principal/rejected"
        study = concurrent_studies(Comparison.PRINCIPAL)["native"]
        failures = {
            "second.json.gz": (46, "scoped"),
            "second-2.json.gz": (30, "conventional"),
        }
        self.assertEqual(set(failures), {path.name for path in root.glob("*.json.gz")})
        for name, (number, label) in failures.items():
            with self.subTest(name=name), gzip.open(root / name, "rt") as stream:
                self.assert_bad_counter(json.load(stream), study.load, number, label)

    def test_rejected_dispatch_trials(self):
        """Keep the nonmonotonic C# counters reproducible on the original samples."""
        import gzip
        import json

        root = HERE.parent / "dispatch"
        for study in (DISPATCH["native"], DISPATCH["pause"]):
            with gzip.open(root / "excluded" / f"{study.name}.json.gz", "rt") as stream:
                self.assert_bad_counter(
                    json.load(stream), study.load, 35, "conventional"
                )

    def test_dispatch_controls(self):
        """Detect ineffective Kestrel configuration and collections in the no-GC arm."""
        counts = {k: {"conventional": 4, "leased": 4, "threadpool": 0} for k in TRIALS}
        dispatch.check_queues(counts, DISPATCH["native"])
        counts["second"]["threadpool"] = 4
        with self.assertRaisesRegex(ValueError, "queue"):
            dispatch.check_queues(counts, DISPATCH["native"])
        batch = {
            "label": "nogc",
            "start": {"collections": [2, 1, 0]},
            "end": {"collections": [2, 1, 0]},
            "stages": [[0] * 11],
        }
        dispatch.check_batch(batch, DISPATCH["pause"])
        batch["end"]["collections"][0] += 1
        with self.assertRaisesRegex(ValueError, "collected"):
            dispatch.check_batch(batch, DISPATCH["pause"])
        with self.assertRaisesRegex(ValueError, "instrumentation"):
            dispatch.check_batch(batch, DISPATCH["native"])

    def test_rejected_route_trial(self):
        """Keep the reason for excluding the original diagnostic trial reproducible."""
        import gzip
        import json

        root = HERE.parent / "linux"
        hosts = PROFILES.diagnostic_hosts(root)
        with gzip.open(root / "rejected/third.json.gz", "rt") as stream:
            data = json.load(stream)
        load.validate(data, hosts, bursts.PROFILE)
        check_route("direct", data["placement"], hosts, load.POOL + 1)
        self.assert_bad_counter(data, bursts.PROFILE, 30, "limited")

    def test_paced_timing(self):
        """Account for out-of-order starts without charging queueing to HTTP."""
        batch = {
            "slots": [1, 0],
            "elapsed": 20,
            "ticks": [6, 8],
            "stages": [
                [11, 0, 1, 1, 1, 1, 0, 0, 0, 0, 1],
                [4, 0, 1, 1, 1, 1, 0, 0, 0, 0, 1],
            ],
        }
        stats = scheduler.arrival_metrics(batch, 1_000_000, 100_000)
        self.assertEqual(4, stats["startDelayP99Us"])
        self.assertEqual(12, stats["scheduledP99Us"])
        self.assertEqual(0.7, stats["meanInFlight"])
        self.assertEqual(100_000, stats["requestsPerSecond"])
        for slots in ([1, 1], [0], [True, 0], [3, 0]):
            with self.assertRaisesRegex(ValueError, "arrival slots"):
                scheduler.arrival_metrics({**batch, "slots": slots}, 1_000_000, 100_000)
        with self.assertRaisesRegex(ValueError, "before"):
            scheduler.arrival_metrics({**batch, "slots": [0, 1]}, 1_000_000, 100_000)

    def test_paced_validation(self):
        """Preserve under-target batches and reject mislabelled rate treatments."""
        study = concurrent_studies(Comparison.STALLS)["ingress"]
        data = {
            "frequency": 1_000_000,
            "rate": 100,
            "observations": [
                {
                    "label": label,
                    "ticks": [20],
                    "elapsed": 20000,
                    "stages": [[2000, 0, 1, 1, 1, 1, 0, 0, 0, 0, 1]],
                    "slots": [0],
                }
                for label in study.labels
            ],
        }
        result = scheduler.pacing({"run": data}, study, 100)
        summary = result["summary"][study.candidate]
        self.assertEqual(0, summary["withinTwoPercent"])
        self.assertEqual(50, summary["minRate"])
        self.assertEqual(1, summary["median"]["lateBy1ms"])
        self.assertIsNone(result["summary"]["scoped"]["onTargetHttp"])
        for row in data["observations"]:
            row["elapsed"] = 10000
        matched = scheduler.pacing({"run": data}, study, 100)
        self.assertEqual(1, matched["summary"]["scoped"]["onTargetHttp"]["pairs"])
        with self.assertRaisesRegex(ValueError, "rate"):
            scheduler.pacing({"run": data}, study, 120)
        data["rate"] = 0
        with self.assertRaisesRegex(ValueError, "slots"):
            scheduler.pacing({"run": data}, study, 0)

    def test_paced_stages(self):
        """Rank by HTTP duration once and keep every phase from the same requests."""
        batch = {
            "ticks": list(range(200, 0, -1)),
            "stages": [
                [0, 200 - i if i < 3 else 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
                for i in range(200)
            ],
            "elapsed": 200,
            "concurrency": 200,
        }
        band = scheduler.near_p99(list(dispatch.samples(batch)), 1_000_000)
        self.assertEqual(2, band["count"])
        self.assertEqual(198.5, band["meanUs"]["http"])
        self.assertEqual(198.5, band["meanUs"]["client"])
        self.assertEqual(0, band["meanUs"]["delivery"])

    def test_paced_evidence(self):
        """Replay both rate targets and the uncapped controls with the same HTTP client and fixed SDK assemblies."""
        PROFILES.paced(HERE.parent / "allocation/principal/stalls/paced")

    def test_scheduler_clocks(self):
        """Bound clock offset in both directions and reject nonoverlapping probes."""
        probes = [{"before": 100, "after": 114, "guest": 200} for _ in range(16)]
        probes[0] = {"before": 200, "after": 208, "guest": 296}
        self.assertEqual((88, 96), scheduler.clock_bounds({"probes": probes}))
        probes[-1]["guest"] = 160
        with self.assertRaisesRegex(ValueError, "clocks"):
            scheduler.clock_bounds({"probes": probes})

    def test_scheduler_crossover(self):
        """Correct cross-machine wire time without adjusting end-to-end duration."""
        batch = {
            "elapsed": 20,
            "concurrency": 1,
            "ticks": [14],
            "stages": [[1, 2, 104, 1, 1, 4, 0, 0, 0, 0, 1]],
        }
        self.assertEqual((98, 104), scheduler.request_bounds(batch))
        (point,) = dispatch.samples(batch, clock_offset=100)
        self.assertEqual(
            (14, 4, 2), (point.total, point.stage.write_to_pipe, point.delivery)
        )
        with self.assertRaisesRegex(ValueError, "timeline"):
            list(dispatch.samples(batch, clock_offset=105))

    def test_scheduler_uncertainty(self):
        """Discard ambiguous intervals, monitor work and observer GC pauses."""
        gaps = [
            {"at": 0, "pause": 0},
            {"at": 8_000_000, "begin": 5_100_000, "pause": 0},
        ]
        self.assertEqual([], list(scheduler.pauses(gaps, 0, 100_000, guest=True)))
        self.assertEqual(
            [(0, 5_100_000)], list(scheduler.pauses(gaps, 0, 0, guest=True))
        )
        gaps[1]["pause"] = 1
        self.assertEqual([], list(scheduler.pauses(gaps, 0, 0, guest=True)))
        with self.assertRaisesRegex(ValueError, "coverage"):
            scheduler.during(gaps, [0, 8_000_000], 0, 9_000_000)

    def test_scheduler_evidence(self):
        """Recompute every placement comparison and reject a changed observer."""
        folder = HERE.parent / "allocation/principal/stalls/scheduler"
        PROFILES.placement(folder)
        with TemporaryDirectory() as destination:
            root = Path(destination)
            for name in ("inputs.json", "monitor.json", "samplers.json"):
                dump(root / name, read_json(folder / name))
            samplers = read_json(root / "samplers.json")
            samplers["sources"]["Host.c"] = "changed"
            dump(root / "samplers.json", samplers)
            with self.assertRaisesRegex(ValueError, "monitor sources"):
                PROFILES.placement(root)

    def test_stall_evidence(self):
        """Verify the legacy sensitivity, fresh trial clocks and heartbeat controls."""
        PROFILES.stalls(HERE.parent / "allocation/principal/stalls")

    def test_latency_survives_invalid_allocation_counter(self):
        """Keep all valid timings but omit byte ratios for the affected load."""
        root = HERE.parent / "allocation/principal"
        hosts = PROFILES.principal_hosts(root)
        study = concurrent_studies(Comparison.PRINCIPAL)["native"]
        trials = load.read_trials(root / "native")
        first = trials["first"]["observations"][0]

        def report():
            """Reduce the same raw trials after each independent mutation."""
            return load.concurrent_summary(
                trials, hosts, study.load, candidate=study.candidate
            )["32"]

        baseline = report()
        first["end"]["allocated"] = first["start"]["allocated"] - 1
        actual = report()
        self.assertEqual(
            [{"trial": "first", "batch": 1, "label": first["label"]}],
            actual.pop("invalidAllocationCounters"),
        )
        for key, metrics in baseline.items():
            del metrics["bytesPerRequest"]
            self.assertEqual(metrics, actual[key])
        first["ticks"][0] = 0
        with self.assertRaisesRegex(ValueError, "Incomplete client"):
            report()

    def test_worker_overlap(self):
        """Allow arbitrary unmeasured slack around each strided worker's requests."""
        batch = {"concurrency": 2, "elapsed": 15, "ticks": [2, 1, 10, 11]}
        self.assertEqual(7, tails.worker_overlap(batch))
        batch["elapsed"] = 30
        self.assertEqual(0, tails.worker_overlap(batch))
        batch["elapsed"] = 11
        with self.assertRaisesRegex(ValueError, "Worker durations"):
            tails.worker_overlap(batch)

    def test_heartbeat_controls(self):
        """Require simultaneous gaps without a recorded pause in either process."""
        beats = [{"at": 100 + i, "pause": 0} for i in (0, 1, 10, 11)]
        batch = {
            "origin": 100,
            "elapsed": 40,
            "concurrency": 1,
            "ticks": [12],
            "stages": [
                {
                    "start": 0,
                    "client": 1,
                    "writeToPipe": 1,
                    "tcpInfo": 0,
                    "dispatch": 0,
                    "service": 9,
                    "age": 0,
                    "pending": 0,
                    "serverGc": 0,
                    "clientGc": 0,
                    "write": 1,
                }
            ],
            "clientBeats": beats,
            "end": {"serverBeats": [row.copy() for row in beats]},
        }
        found = tails.heartbeat(batch, 1000)
        self.assertEqual(1, found["both"])
        self.assertEqual(9000, found["longestAllWaitingUs"])
        self.assertEqual(0, found["shifted"])
        for beat in beats[2:]:
            beat["pause"] = 1
        self.assertEqual(0, tails.heartbeat(batch, 1000)["both"])
        beats[2]["at"] = 101
        with self.assertRaisesRegex(ValueError, "heartbeat order"):
            tails.heartbeat(batch, 1000)

    def test_nonmonotonic_allocations(self):
        """Enforce a strict byte counter for allocation-specific analysis."""
        batch = {
            "label": "control",
            "ticks": [1, 2],
            "elapsed": 3,
            "start": {"allocated": 500, "ticks": 1, "collections": [1, 0, 0]},
            "end": {"allocated": 400, "ticks": 2, "collections": [2, 1, 0]},
        }
        with self.assertRaisesRegex(ValueError, "allocation counter for control"):
            load.metrics(batch, 1000, load.Load(count=2))
        batch["end"]["allocated"] = 600
        self.assertEqual(
            50, load.metrics(batch, 1000, load.Load(count=2))["bytesPerRequest"]
        )

    def test_database_routes(self):
        """Reject mixed connections, missing probes and a forwarded run filed as direct."""
        labels = ("conventional", "leased")
        with runner("host", labels) as host:
            db = Database(45901, "Password='masked;value';Username=postgres")
            self.assertEqual(
                "Host=127.0.0.1;Port=45901;" + db.options,
                host.connection("leased", db, None),
            )
            check_route("host", None, labels, 64)
        peers = {label: {"total": 65, "direct": 65} for label in labels}
        placement = {"route": "direct", "image": IMAGE, "connections": peers}
        check_route("direct", placement, labels, 65)
        with self.assertRaisesRegex(ValueError, "route"):
            check_route("direct", placement, labels, 64)
        peers["leased"]["direct"] = 64
        with self.assertRaisesRegex(ValueError, "route"):
            check_route("direct", placement, labels, 65)
        for counts in peers.values():
            counts["direct"] = 0
        with self.assertRaisesRegex(ValueError, "route"):
            check_route("direct", placement, labels, 65)
        placement["route"] = "forwarded"
        check_route("forwarded", placement, labels, 65)
        with self.assertRaisesRegex(ValueError, "route"):
            check_route("host", placement, labels, 65)
        with self.assertRaisesRegex(ValueError, "route"):
            check_route("direct", None, labels, 65)

    def test_simultaneous_idle_probes(self):
        """Require simultaneous idle delays during the reader wait and exclude probe GC."""
        batch = {
            "label": "leased",
            "elapsed": 50000,
            "signals": {
                "conventional": [[1000, 6000, 0]],
                "leased": [[1500, 6000, 0]],
                "limited": [[3000, 8000, 0]],
            },
            "ticks": [11000],
            "stages": [[100, 200, 200, 9000, 100, 200, 0, 4, 1, 0, 0, 0, 0, 0]],
        }
        frequency = 1_000_000
        (sample,) = bursts.observations(batch, frequency)
        summary = bursts.describe([sample], frequency)
        self.assertEqual(3000, summary["meanSharedUs"])
        self.assertEqual(1200, summary["meanUs"]["delivery"])
        self.assertEqual(9000, summary["meanUs"]["reader"])
        named = dict(reversed(sample.stage._asdict().items()))
        named["worker_delay"] = -10
        batch["stages"] = [named]
        (updated,) = bursts.observations(batch, frequency)
        self.assertEqual(sample.stage._replace(worker_delay=-10), updated.stage)
        self.assertEqual(summary, bursts.describe([updated], frequency))
        for bad in (
            sample.stage[:-1],
            {**named, "switched": False},
            {**named, "other": 1},
            {**named, "start": -1},
            {**named, "reader": 11000},
        ):
            batch["stages"] = [bad]
            with self.assertRaises(ValueError):
                list(bursts.observations(batch, frequency))
        self.assertEqual(1, summary["bothIdle"])
        self.assertEqual(0, summary["shifted"])
        batch["signals"]["limited"] = [[6000, 9000, 0]]
        self.assertEqual([], bursts.intervals(batch, frequency)[1])
        batch["signals"]["limited"] = [[3000, 8000, 1]]
        self.assertEqual([], bursts.intervals(batch, frequency)[1])
        batch["signals"]["limited"] = []
        with self.assertRaisesRegex(ValueError, "signal"):
            bursts.intervals(batch, frequency)

    def test_burst_groups_and_queued_sessions(self):
        """Distinguish overlapping requests from independent episodes and verify measured admissions."""
        root = HERE.parent / "burst"
        batch = {
            "label": "leased",
            "elapsed": 40,
            "ticks": [10] * 4,
            "signals": {k: [[0, 40, 0]] for k in ("conventional", "leased", "limited")},
            "stages": [
                [0, 0, 0, 10, 0, 0, 0, 0, 0, 0, 0, 0, 0, start]
                for start in (16, 0, 8, 26)
            ],
        }
        events = list(bursts.observations(batch, 1000))
        self.assertEqual([3, 1], [g["requests"] for g in bursts.clusters(events)])
        hosts = bursts.session_hosts(root / "serial")
        self.assertEqual(hosts["leased"]["binaries"], hosts["queued"]["binaries"])
        self.assertEqual(hosts["leased"]["before"], hosts["queued24"]["before"])
        PROFILES.verify(root)

    def test_socket_correlation(self):
        """Reject duplicate ordinals, time outside a request and lost server phases."""
        probe = runpy.run_path(str(HERE.parent / "profile_io.py"))
        sample = [1, 1, 2, 70, 3, 1, 12, 1, 176, 777, 2, 0, 0, 0]
        backend = {(12, 1): [5, 7, 10]}
        event = probe["event"]
        actual = event("split", 100, sample, 1_000_000, backend)
        self.assertEqual(50, actual["residual"])
        self.assertEqual(22, actual["finish"])
        self.assertEqual(1, actual["multiple"])
        with self.assertRaisesRegex(ValueError, "ordinal"):
            event("split", 100, sample, 1_000_000, backend)
        with self.assertRaisesRegex(ValueError, "boundary"):
            event("split", 77, sample, 1_000_000, {})
        with self.assertRaisesRegex(ValueError, "durations"):
            event("split", 100, sample, 1_000_000, {(12, 1): [7, 10]})

    def test_parallel_lease_evidence(self):
        """Reconcile session calls with all backend executions and verify equal DLLs."""
        import gzip
        import json

        root = HERE.parent / "io"
        probe = runpy.run_path(str(root.parent / "profile_io.py"))
        hosts = load.expected_hosts(root / "serial", "parallel")
        self.assertEqual(hosts["pooled"]["binaries"], hosts["leased"]["binaries"])
        self.assertEqual(
            hosts["pooled"]["before"]["sql"], hosts["leased"]["before"]["sql"]
        )
        with gzip.open(root / "long/first.json.gz", "rt") as stream:
            data = json.load(stream)
        spec = probe["COMPARISONS"]["long"]
        load.validate(data, hosts, spec)
        data["sessionCalls"]["leased"] -= 1
        with self.assertRaisesRegex(ValueError, "Session read count"):
            load.validate(data, hosts, spec)
        probe["verify"](root)

    def test_async_state_comparison(self):
        """Reconcile the pinned baseline, execution counts, default collation and binary swap."""
        root = HERE.parent / "tail"
        hosts = load.expected_hosts(root / "serial", "async-state")
        baseline = load.expected_hosts(HERE.parent / "allocation/serial")
        for label in ("scratch", "recycled"):
            self.assertEqual(hosts[label]["before"], baseline["scratch"]["before"])
        for trial in TRIALS:
            scans = partition_scans(
                read_json(root / "serial" / trial / "plans.json"),
                REGISTRY["async-state"].study.lookups,
            )
            for label in ("scratch", "recycled"):
                self.assertIn("partition_key", scans[label]["Index Cond"])
                self.assertIn("order_id", scans[label]["Index Cond"])
        probe = runpy.run_path(str(root.parent / "profile_tail.py"))
        probe["verify"](root)

    def test_tail_diagnostics(self):
        """Reject impossible intervals, swapped worker binaries and missing slow observations."""
        import gzip
        import json

        root = HERE.parent / "tail"
        probe = runpy.run_path(str(root.parent / "profile_tail.py"))
        diagnostic = root / "diagnostic"
        with gzip.open(diagnostic / "first.json.gz", "rt") as stream:
            data = json.load(stream)
        batch = data["observations"][0]
        sample = batch["stages"][0]
        total = batch["ticks"][0]
        spans = probe["segments"](total, sample, data["frequency"])
        self.assertAlmostEqual(sum(spans), total * 1e6 / data["frequency"])
        sample[3] = total
        with self.assertRaisesRegex(ValueError, "timestamps"):
            probe["segments"](total, sample, data["frequency"])
        inputs = read_json(diagnostic / "inputs.json")
        inputs["binaries"]["workers"] = inputs["binaries"]["conventional"]
        with TemporaryDirectory() as tmp:
            dump(Path(tmp) / "inputs.json", inputs)
            with self.assertRaisesRegex(ValueError, "diagnostic inputs"):
                probe["diagnostic_hosts"](Path(tmp))
        for result in read_json(diagnostic / "stages.json").values():
            self.assertGreaterEqual(
                result["tail"]["count"], result["all"]["count"] * 0.01
            )
            self.assertGreater(
                result["tail"]["meanTotalUs"], result["all"]["meanTotalUs"]
            )
        self.assertEqual(probe["percentile"](list(range(1, 101))), 99)

    def test_json_allocations(self):
        """Replay the two startup orders, byte profiles and identical primary-key plans."""
        root = HERE.parent / "allocation"
        hosts = load.expected_hosts(root / "serial")
        for name in ("serial", "reverse"):
            folder = root / name
            self.assertEqual(load.expected_hosts(folder), hosts)
            for trial in TRIALS:
                data = read_json(folder / trial / "prepared.json")
                if name == "reverse":
                    self.assertEqual(data["startup"], list(reversed(hosts)))
                for label in ("inline", "scratch"):
                    self.assertEqual(
                        data["hosts"][label]["before"], hosts["inline"]["before"]
                    )
                plans = read_json(folder / trial / "plans.json")
                scans = partition_scans(plans, REGISTRY["allocation"].study.lookups)
                for label in ("inline", "scratch"):
                    self.assertIn("partition_key", scans[label]["Index Cond"])
                    self.assertIn("order_id", scans[label]["Index Cond"])
        original = read_json(EXECUTION / "execution/first/prepared.json")["hosts"]
        inputs = {label: original[label] for label in ("conventional", "inline")}
        self.assertEqual(
            load.trace_summary(root / "discovery", inputs),
            read_json(root / "discovery/summary.json"),
        )
        folder = root / "serial/traces"
        self.assertEqual(
            load.trace_summary(folder, hosts), read_json(folder / "summary.json")
        )
        finish = runpy.run_path(str(HERE / "compare_finish.py"))
        self.assertEqual(
            finish["summary"](root / "serial"),
            read_json(root / "serial/finish-summary.json"),
        )

    def test_concurrent_samples(self):
        """Reject unaccounted SQL and check nearest-rank tails against raw client ticks."""
        import gzip
        import json

        root = HERE.parent / "allocation/serial"
        hosts = load.expected_hosts(root)
        folder = root / "concurrent"
        self.assertEqual(
            load.concurrent_summary(folder, hosts),
            read_json(folder / "summary.json"),
        )
        with gzip.open(folder / "first.json.gz", "rt") as stream:
            data = json.load(stream)
        batch = data["observations"][0]
        freq = data["frequency"]
        row = load.metrics(batch, freq)
        ticks = sorted(batch["ticks"])
        self.assertAlmostEqual(
            row["p99Us"], ticks[-(len(ticks) // 100 + 1)] * 1e6 / freq
        )
        batch["end"]["collections"][0] = batch["start"]["collections"][0] - 1
        with self.assertRaisesRegex(ValueError, "GC"):
            load.metrics(batch, freq)
        digest = hosts["scratch"]["before"]["statementSha256"]
        data["after"]["scratch"][0]["plans"][digest][0] += 1
        with self.assertRaisesRegex(ValueError, "Pool execution"):
            load.validate(data, hosts)

    def test_native_execution(self):
        """Check both connection policies and reject a missed leased request."""
        self.check_native_comparisons(EXECUTION, "execution")
        self.check_native_comparisons(EXECUTION, "session")
        data = read_json(EXECUTION / "session/first/prepared.json")
        data["sessionCalls"]["conventional"] -= 1
        with self.assertRaisesRegex(ValueError, "session call counts"):
            checked_hosts(data, REGISTRY["session"].study)

    def test_driver_controls(self):
        """Recompute intervals from raw ticks and reject changes to a control or session."""
        import gzip
        import json

        root = EXECUTION / "driver-data"
        probe = runpy.run_path(str(EXECUTION.parent / "profile_execution.py"))
        self.assertEqual(probe["report"](root), read_json(root / "summary.json"))
        with gzip.open(root / "lifetime/first.json.gz", "rt") as stream:
            data = json.load(stream)
        data["after"][0]["pid"] += 1
        with self.assertRaisesRegex(ValueError, "backend"):
            probe["check_trial"](data, "lifetime")
        data["variants"]["padded"] += " "
        with self.assertRaisesRegex(ValueError, "padding"):
            probe["check_trial"](data, "lifetime")

    def test_buffered_comparisons(self):
        """Verify fresh native timings against the unchanged lookup and guard evidence."""
        self.check_native_comparisons(FIXED, "buffered")

    def test_binding_comparisons(self):
        """Replay direct binding against the same SQL and validate the separate timers."""
        self.check_native_comparisons(BINDING, "binding")
        probe = runpy.run_path(str(HERE.parent / "profile_stages.py"))
        root = BINDING / "stages"
        trials = [read_json(root / name / "stages.json") for name in TRIALS]
        manifest = read_json(root / "readers.json")
        self.assertEqual(
            probe["paired"](trials, manifest), read_json(root / "profile.json")
        )
        for name, data in zip(TRIALS, trials, strict=True):
            prepared = read_json(BINDING / "binding" / name / "prepared.json")
            self.assertEqual(data["sdk"], read_json(BINDING / "binding/sdk.json"))
            for label, host in data["hosts"].items():
                timed = prepared["hosts"][label]
                self.assertNotEqual(host["binaries"], timed["binaries"])
                for key in ("seed", "version", "layout"):
                    self.assertEqual(host[key], timed[key])
                self.assertEqual(host["before"]["sql"], timed["before"]["sql"])

        del trials[0]["probes"]["typed-entry.patch"]
        with self.assertRaisesRegex(ValueError, "Instrumentation"):
            probe["paired"](trials, manifest)

    def test_stage_profiles(self):
        """Replay independent diagnostics and reject missed calls or altered timing code."""
        probe = runpy.run_path(str(HERE.parent / "profile_stages.py"))
        initial = read_json(FIXED / "before.json")
        trials = [read_json(FIXED / name / "stages.json") for name in TRIALS]
        expected = read_json(FIXED / "profile.json")
        manifest = read_json(FIXED / "readers.json")
        self.assertEqual(probe["summary"](initial, trials, manifest), expected)
        with self.assertRaisesRegex(ValueError, "Wrong reader configuration"):
            probe["paired"](trials, {})
        baseline = read_json(FIXED / "buffered/first/prepared.json")["hosts"]
        for record in [initial, *trials]:
            for label, host in record["hosts"].items():
                reference = baseline[label]
                for key in ("seed", "version", "layout"):
                    self.assertEqual(host[key], reference[key])
                self.assertEqual(host["before"]["sql"], reference["before"]["sql"])
        initial["samples"][0]["decode"]["calls"] -= 1
        with self.assertRaisesRegex(ValueError, "Incomplete stage"):
            probe["report"](initial)
        trials[0]["probes"].clear()
        with self.assertRaisesRegex(ValueError, "Instrumentation"):
            probe["paired"](trials, manifest)

    def test_partition_comparisons(self):
        """Keep the earlier schema change reproducible from its own SDK commits."""
        self.check_native_comparisons(HERE.parent / "final", "partition")

    def test_column_comparisons(self):
        """Verify fresh ordering and lookup results on the original default schema."""
        self.check_native_comparisons(HERE.parent / "column", "equality")

    def test_column_equality_requires_the_reviewed_predicates_and_original_schema(self):
        """Reject either a different SQL treatment or an accidental schema change."""
        out = HERE.parent / "column/equality"
        study = REGISTRY["equality"].study
        plans = read_json(out / "first/plans.json")
        plans["column_equality"]["partitions"]["cohesive_orders"] = "C"
        with self.assertRaisesRegex(ValueError, "collations"):
            partition_scans(plans, study.lookups)
        data = read_json(out / "first/prepared.json")
        for stage in ("before", "after"):
            data["hosts"]["column_equality"][stage] = data["hosts"]["forced_c"][stage]
        with self.assertRaisesRegex(ValueError, "Unexpected lookup SQL"):
            check_hosts(out, checked_hosts(data, study), "native", study)

    def test_pinned_evidence(self):
        """Verify the repeated scans and reject missing catalog evidence on a new run."""
        out = PARTITION / "pinned"
        self.assertEqual(report(out), read_json(out / "summary.json"))
        reference = read_json(HERE / "validation/first/prepared.json")["hosts"]
        hosts = read_json(out / "first/prepared.json")["hosts"]
        for label, original in zip(COLLATIONS, PROVIDER, strict=True):
            lookup = hosts[label]["before"]
            self.assertEqual(
                [lookup["sql"]], reference[original]["initial"]["statements"]
            )
            self.assertEqual(lookup["types"], reference[original]["before"]["types"])
        for trial in ("first", "second", "third"):
            plans = read_json(out / trial / "plans.json")
            scans = partition_scans(plans, REGISTRY["partition"].study.lookups)
            self.assertEqual(scans["default_collation"]["Node Type"], "Seq Scan")
            for column in ("partition_key", "order_id"):
                self.assertIn(column, scans["c_collation"]["Index Cond"])
            plans["c_collation"]["partitions"].clear()
            with self.assertRaisesRegex(ValueError, "collations"):
                partition_scans(plans, REGISTRY["partition"].study.lookups)

    def test_partition_evidence(self):
        """Check the observed plan change against the original native lookup inputs."""
        out = PARTITION / "native"
        self.assertEqual(report(out), read_json(out / "summary.json"))
        sdk = read_json(out / "sdk.json")
        # These digests identify the retired patches at eval commit 1a820607.
        previous = read_json(HERE / "native/sdk.json")
        self.assertEqual(
            sdk,
            {
                **previous,
                "experiment": "archive-partition",
                "schemaPatchSha256": "b34e6af1239c75f99859b3709b998ddaa5017ffb599d0331645843a078a3fdb7",
                "planPatchSha256": "61fb268a4ac07cc95b2fd323aaf007a21cb02c137a77d15a67189993d8fa47e2",
            },
        )
        self.assertEqual(
            read_json(out / "boundaries/checked.json"),
            read_json(HERE / "native/boundaries/checked.json"),
        )
        reference = read_json(HERE / "native/first/prepared.json")["hosts"]
        contract = read_json(out / "contract.json")
        suite = HERE.parents[2] / "conditions/cohesive/tests/contract_tests.py"
        self.assertEqual(contract["suiteSha256"], sha(suite))
        self.assertEqual(len(contract["observations"]), 52)
        for trial in ("first", "second", "third"):
            with self.subTest(trial=trial):
                data = read_json(out / trial / "prepared.json")
                candidate = data["hosts"]["direct"]
                self.assertEqual(contract["image"], candidate["version"])
                self.assertEqual(
                    contract["applicationSha256"],
                    candidate["binaries"]["Fulfillment.Application.dll"],
                )
                for label, host in data["hosts"].items():
                    self.assertEqual(host["seed"], reference[label]["seed"])
                    self.assertEqual(
                        host["before"]["sql"], reference[label]["before"]["sql"]
                    )
                    self.assertEqual(host["after"]["custom"], host["before"]["custom"])
                scans = partition_scans(
                    read_json(out / trial / "plans.json"),
                    REGISTRY["archive-partition"].study.lookups,
                )
                self.assertEqual(scans["conventional"]["Index Name"], "orders_pkey")
                self.assertEqual(scans["decode"]["Node Type"], "Seq Scan")
                self.assertEqual(
                    scans["decode"]["Rows Removed by Filter"],
                    expanded_counts()["parents"],
                )
                self.assertEqual(scans["direct"]["Index Name"], "cohesive_orders_pkey")
                self.assertEqual(scans["decode"]["Shared Hit Blocks"], 31)
                self.assertEqual(scans["direct"]["Shared Hit Blocks"], 3)
                for key in ("partition_key", "order_id"):
                    self.assertIn(key, scans["direct"]["Index Cond"])

    def test_partition_mismatch(self):
        """Reject swapped treatments and plans for the wrong result size."""
        plans = read_json(PARTITION / "native/first/plans.json")
        swapped = {**plans, "direct": plans["decode"]}
        with self.assertRaisesRegex(ValueError, "collations"):
            partition_scans(swapped, REGISTRY["archive-partition"].study.lookups)
        plans["direct"]["plan"][0]["Plan"]["Actual Rows"] = 512
        with self.assertRaisesRegex(ValueError, "cardinality"):
            partition_scans(plans, REGISTRY["archive-partition"].study.lookups)

    def test_native_evidence(self):
        """Verify the exact inputs, prepared lookups and workload recorded for #208."""
        native = HERE / "native"
        validation = HERE / "validation"
        for folder, engine in ((native, "native"), (validation, "pglite")):
            summary = report(folder)
            self.assertEqual(summary["engine"], engine)
            self.assertEqual(summary, read_json(folder / "summary.json"))

        sdk = read_json(native / "sdk.json")
        self.assertEqual(sdk, read_json(validation / "sdk.json"))
        self.assertEqual(
            sdk["orderingPatchSha256"],
            "128e3b9d53156355b8b07d17cfdd275dd3f9e257b01568194cc995ec88404997",
        )
        self.assertEqual(
            read_json(native / "boundaries/checked.json")["observations"],
            read_json(validation / "boundaries/checked.json")["observations"],
        )

        # The trial verifier already requires stable hosts across all three trials.
        # Pin this archive to the inspected image without constraining fresh runs.
        reference = read_json(validation / "first/prepared.json")["hosts"]
        timed = 0
        for trial in ("first", "second", "third"):
            data = read_json(native / trial / "prepared.json")
            for label, host in data["hosts"].items():
                with self.subTest(trial=trial, reader=label):
                    self.assertEqual(
                        host["version"],
                        "sha256:742f40ea20b9ff2ff31db5458d127452988a2164df9e17441e191f3b72252193",
                    )
                    captured = reference[label]
                    self.assertEqual(host["seed"], captured["seed"])
                    before = host["before"]
                    self.assertEqual([before["sql"]], captured["initial"]["statements"])
                    self.assertEqual(before["types"], captured["before"]["types"])
                    executions = sum(
                        host["after"][kind] - before[kind]
                        for kind in ("generic", "custom")
                    )
                    self.assertEqual(executions, 10_800)
                    timed += executions
        self.assertEqual(timed, 97_200)


if __name__ == "__main__":
    unittest.main()
