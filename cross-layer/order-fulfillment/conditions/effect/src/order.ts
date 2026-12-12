import { Effect, Schema } from "effect";

const Shipping = Schema.Struct({
  id: Schema.String, status: Schema.String, held: Schema.Boolean,
  remaining: Schema.Int
});
export type Order = typeof Shipping.Type;

class Conflict extends Schema.TaggedError<Conflict>()("Conflict", {}) {}

export function ship(order: Order, quantity: number) {
  return Effect.gen(function* () {
    if (order.held || quantity > order.remaining)
      return yield* new Conflict();
    return { ...order, remaining: order.remaining - quantity, status: order.remaining === quantity ? "Shipped" : "Packed" };
  }).pipe(Effect.catchTag("Conflict", () => Effect.succeed(409)), Effect.runSync);
}
