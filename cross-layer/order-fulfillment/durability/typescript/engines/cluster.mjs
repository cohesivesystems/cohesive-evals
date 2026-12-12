import { Effect, Layer, Redacted, Schema } from "effect";
import * as Digest from "effect/crypto/Digest";
import { Activity, Workflow, WorkflowEngine } from "effect/workflow";
import { ClusterWorkflowEngine, SingleRunner } from "effect/cluster";
import * as PgClient from "@effect/sql-pg/PgClient";
import { appendFileSync } from "node:fs";

const [, , engine, phase, marker] = process.argv;
const pg = PgClient.layer({ host: "127.0.0.1", port: Number(process.env.PGPORT),
  username: "postgres", database: engine, password: Redacted.make("fixture-only") });
const cluster = SingleRunner.layer().pipe(Layer.provide([pg, Digest.layerWebCrypto]));
const base = ClusterWorkflowEngine.layer.pipe(Layer.provide(cluster));
const service = WorkflowEngine.WorkflowEngine;
const saga = engine === "alchemy" ? (await import("@alchemy.run/domain/EffectCluster")).sagaEngine : null;
const live = saga ? Layer.effect(service, Effect.map(service, saga)).pipe(Layer.provide(base)) : base;
const workflow = Workflow.make("Recovery", {
  payload: { id: Schema.String }, success: Schema.String, idempotencyKey: ({ id }) => id
});
const program = workflow.toLayer(() => Effect.gen(function* () {
  yield* Activity.make({ name: "first", execute: Effect.sync(() => appendFileSync(marker, "first\n")) });
  yield* Activity.make({ name: "second", execute: Effect.sync(() => {
    if (phase === "start") process.kill(process.pid, "SIGKILL");
    appendFileSync(marker, "second\n");
  }) });
  return "done";
})).pipe(Layer.provideMerge(live));
await Effect.runPromise(Effect.gen(function* () {
  const payload = { id: "one" };
  const id = yield* workflow.executionId(payload);
  if (phase === "start") yield* workflow.execute(payload, { discard: true });
  while (true) {
    const result = yield* workflow.poll(id);
    if (result._tag === "Some" && result.value._tag === "Complete") {
      const value = yield* result.value.exit;
      if (value !== "done") throw Error("Unexpected completion");
      console.log(JSON.stringify({ engine, id, value }));
      return;
    }
    yield* Effect.sleep("250 millis");
  }
}).pipe(Effect.provide(program)));
