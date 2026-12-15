import * as Domain from "@alchemy.run/domain";
import { Effect, Layer, Option, Schema } from "effect";
import { Fulfillment, Shipment, Move, Ship } from "./dist/order.js";
import { runtimeFor } from "./host.mjs";

class History extends Domain.View("History", {
  from: [Shipment], key: Shipment,
  state: Schema.Struct({ quantities: Schema.Array(Schema.Int) }),
  initial: { quantities: [] },
  evolve: { Shipped: (state, event) => ({ quantities: [...state.quantities, event.quantity] }) }
}) {}

class WithHistory extends Domain.Model("Fulfillment", {
  aggregates: [Shipment], views: [History]
}) {}

const model = process.argv[2] === "upgrade"
  ? WithHistory.layer(Layer.empty, { lazy: ["History"] })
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
