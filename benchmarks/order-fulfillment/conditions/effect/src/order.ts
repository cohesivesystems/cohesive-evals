import { Effect, Schema } from "effect";

const Shipping = Schema.Struct({
  id: Schema.String, status: Schema.String, held: Schema.Boolean, remaining: Schema.Int
});
export type Order = typeof Shipping.Type;
const Quantity = Schema.Struct({ quantity: Schema.Int.check(Schema.isBetween({ minimum: 1, maximum: 2147483647 })) });

class Conflict extends Schema.TaggedError<Conflict>()("Conflict", {}) {}
class UnknownCommand extends Schema.TaggedError<UnknownCommand>()("UnknownCommand", {}) {}

export const transition = Effect.fn("Order.transition")(function* (order: Order, action: string, body: unknown) {
  switch (action) {
    case "shipping": return order;
    case "submit":
      if (order.status !== "Draft") return yield* new Conflict();
      return { ...order, status: "Submitted" };
    case "cancel":
      if (!["Draft", "Cancelled"].includes(order.status)) return yield* new Conflict();
      return { ...order, status: "Cancelled" };
    case "pack":
    case "unpack":
      if (!["Submitted", "Packed"].includes(order.status)) return yield* new Conflict();
      return { ...order, status: action === "pack" ? "Packed" : "Submitted" };
    case "hold":
    case "release":
      if (order.status !== "Packed") return yield* new Conflict();
      return { ...order, held: action === "hold" };
    case "ship": {
      const { quantity } = yield* Schema.decodeUnknownEffect(Quantity)(body);
      if (order.status !== "Packed" || order.held || quantity > order.remaining) return yield* new Conflict();
      const remaining = order.remaining - quantity;
      return { ...order, remaining, status: remaining ? "Packed" : "Shipped" };
    }
    default: return yield* new UnknownCommand();
  }
});

export function change(order: Order, action: string, body: unknown): Order | number {
  return transition(order, action, body).pipe(
    Effect.catchTags({
      Conflict: () => Effect.succeed(409),
      UnknownCommand: () => Effect.succeed(404),
      SchemaError: () => Effect.succeed(400)
    }),
    Effect.runSync
  );
}
