import { stackConstant } from "alchemy/Runtime/Bootstrap";
import { Effect, Layer, Redacted, ManagedRuntime } from "effect";
import * as Digest from "effect/crypto/Digest";
import { ClusterWorkflowEngine, SingleRunner } from "effect/cluster";
import * as PgClient from "@effect/sql-pg/PgClient";
import { RunnerHost } from "@alchemy.run/effect-cluster/Host";
import { layerObjectHost } from "@alchemy.run/effect-cluster/ObjectHost";
import { layerEntities } from "@alchemy.run/domain/EffectCluster";

// Emulate the deployment bootstrap in one local runner. Defer joining until
// the model has registered its objects and the runner's startup callbacks.
export function runtimeFor(model) {
  globalThis.__ALCHEMY_RUNTIME__ = true;
  const pg = PgClient.layer({ url: Redacted.make(process.env.CLUSTER_DATABASE_URL) });
  const cluster = SingleRunner.layer().pipe(Layer.provideMerge([pg, Digest.layerWebCrypto]));
  const engine = ClusterWorkflowEngine.layer.pipe(Layer.provideMerge(cluster));
  let launch;
  const runner = Layer.succeed(RunnerHost, {
    host: (hosted, join) => Effect.sync(() => {
      const instance = Effect.provide(hosted.instance, hosted.context);
      launch = Layer.merge(hosted.entity.toLayer(instance, hosted.options), join);
    })
  });
  const host = layerObjectHost("Orders", { main: import.meta.url, pool: Layer.empty })
    .pipe(Layer.provide([runner, stackConstant("Shipping", "probe")]));
  const live = model.pipe(Layer.provide(layerEntities()), Layer.provide(host));
  return ManagedRuntime.make(Layer.unwrap(Effect.sync(() => launch))
    .pipe(Layer.provideMerge(live), Layer.provideMerge(engine)));
}
