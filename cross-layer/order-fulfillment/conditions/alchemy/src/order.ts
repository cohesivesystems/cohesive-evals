import * as Domain from "@alchemy.run/domain";
import { Schema } from "effect";

const Shipping = Schema.Struct({
  id: Schema.String, status: Schema.String, held: Schema.Boolean,
  remaining: Schema.Int
});
export type Order = typeof Shipping.Type;

class Denied extends Domain.Rejection("Denied", {}) {}
class Shipped extends Domain.Event("Shipped", { quantity: Schema.Int }) {}
class Ship extends Domain.Command("Ship", {
  input: { id: Schema.String, quantity: Schema.Int },
  events: [Shipped], rejects: [Denied]
}) {}

function decide(order: Order, { quantity }: Ship) {
  return !order.held && quantity <= order.remaining
    ? [new Shipped({ quantity })] : new Denied();
}

function evolve(order: Order, event: Shipped) {
  return { ...order, remaining: order.remaining - event.quantity, status: order.remaining === event.quantity ? "Shipped" : "Packed" };
}

class Shipment extends Domain.Aggregate("Shipment", {
  id: Schema.String, state: Shipping, commands: [Ship],
  initial: { id: "", status: "Submitted", held: false, remaining: 0 },
  keyOf: command => command.id,
  decide: { Ship: decide },
  evolve: { Shipped: evolve }
}) {}

export function ship(order: Order, quantity: number) {
  const decision = decide(order, new Ship({ id: order.id, quantity }));
  if (decision instanceof Denied) return 409;
  return evolve(order, decision[0]);
}
