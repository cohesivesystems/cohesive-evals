import * as Domain from "@alchemy.run/domain";
import { Effect, Schema } from "effect";

const Shipping = Schema.Struct({
  id: Schema.String, status: Schema.String, held: Schema.Boolean,
  remaining: Schema.Int, released: Schema.Int
});
export type Order = typeof Shipping.Type;

function conventional(order: Order, quantity: number) {
  const released = order.released + quantity;
  if (!order.held || released > order.remaining) return 409;
  return { ...order, released };
}

class Conflict extends Schema.TaggedError<Conflict>()("Conflict", {}) {}

function effect(order: Order, quantity: number) {
  return Effect.gen(function* () {
    if (!order.held || quantity > order.remaining - order.released)
      return yield* new Conflict();
    return { ...order, released: order.released + quantity };
  }).pipe(Effect.catchTag("Conflict", () => Effect.succeed(409)), Effect.runSync);
}

class Denied extends Domain.Rejection("Denied", {}) {}
class Granted extends Domain.Event("Granted", { quantity: Schema.Int }) {}
class Grant extends Domain.Command("Grant", {
  input: { id: Schema.String, quantity: Schema.Int },
  events: [Granted], rejects: [Denied]
}) {}

function decide(order: Order, { quantity }: Grant) {
  return order.held && order.released + quantity <= order.remaining
    ? [new Granted({ quantity })] : new Denied();
}

function evolve(order: Order, event: Granted) {
  return { ...order, released: order.released + event.quantity };
}

class Shipment extends Domain.Aggregate("Shipment", {
  id: Schema.String, state: Shipping, commands: [Grant],
  initial: { id: "", status: "Submitted", held: false, remaining: 0, released: 0 },
  keyOf: command => command.id,
  decide: { Grant: decide },
  evolve: { Granted: evolve }
}) {}

function alchemy(order: Order, quantity: number) {
  const decision = decide(order, new Grant({ id: order.id, quantity }));
  if (decision instanceof Denied) return 409;
  return evolve(order, decision[0]);
}

const implementations = { conventional, effect, alchemy };
const selected = process.env.STACK;
if (!selected || !Object.hasOwn(implementations, selected)) throw Error("Unknown stack");
export const grant = implementations[selected as keyof typeof implementations];
