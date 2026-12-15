import * as Domain from "@alchemy.run/domain";
import { Effect, Layer, Option, Schema, Schedule } from "effect";
import { deliver } from "./delivery.mjs";
import { runtimeFor } from "./host.mjs";

const { Fulfillment, Shipment, Move, Ship, Shipped } = await import(
  process.env.EVENT_VERSION === "2" ? "./dist/order-v2.js" : "./dist/order.js");

class History extends Domain.View("History", {
  from: [Shipment], key: Shipment,
  state: Schema.Struct({ quantities: Schema.Array(Schema.Int) }),
  initial: { quantities: [] },
  evolve: { Shipped: (state, event) => ({ quantities: [...state.quantities, event.quantity] }) }
}) {}

const subscribers = JSON.parse(process.env.SUBSCRIBERS);
const projections = subscribers.map(name => Domain.Projection(name, {
  from: [Shipment], key: Shipment, on: [Shipped]
}));
const handlers = projections.map((projection, index) => projection.toLayer(Effect.succeed(
  batch => Effect.forEach(batch, ({ key, envelope, event }) =>
    Effect.tryPromise(() => deliver(subscribers[index], key.id, envelope.commandId, event.quantity, event.unit))
      .pipe(Effect.retry({ schedule: Schedule.spaced("250 millis"), times: 2 }), Effect.orDie), { discard: true })
)));

class WithHistory extends Domain.Model("Fulfillment", {
  aggregates: [Shipment], views: [History], projections
}) {}

const model = process.argv[2] === "upgrade"
  ? WithHistory.layer(handlers.length ? Layer.mergeAll(...handlers) : Layer.empty, { lazy: ["History"] })
  : Fulfillment.layer(Layer.empty);
const runtime = runtimeFor(model);

export function execute(id, action, input) {
  return runtime.runPromise(Effect.gen(function* () {
    const orders = yield* Shipment;
    if (action === "history") {
      const history = yield* History;
      return Option.getOrThrow(yield* history.get(Shipment.ref(id)));
    }
    if (action === "shipping") return { id, ...yield* orders.get(Shipment.ref(id)) };
    if (action === "pack") {
      yield* orders.send(new Move({ id, action: "submit" }));
      yield* orders.send(new Move({ id, action: "pack" }));
      return { id };
    }
    const receipt = yield* orders.send(new Ship({ id, quantity: input.quantity }),
      { commandId: input.key });
    return { id, key: input.key, quantity: receipt.events[0].quantity };
  }).pipe(Effect.catchTags({
    Denied: () => Effect.succeed({ code: "NotShippable" }),
    CommandIdReused: () => Effect.succeed({ code: "KeyReused" })
  })));
}
