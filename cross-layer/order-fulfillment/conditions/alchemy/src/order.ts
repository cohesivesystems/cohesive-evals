import * as Domain from "@alchemy.run/domain";
import { Schema } from "effect";

const Shipping = Schema.Struct({
  status: Schema.String, held: Schema.Boolean, remaining: Schema.Int
});
type State = typeof Shipping.Type;
export type Order = State & { id: string };

const Action = Schema.Literals(["submit", "cancel", "pack", "unpack", "hold", "release"]);
const Quantity = Schema.Struct({ quantity: Schema.Int.check(Schema.isBetween({ minimum: 1, maximum: 2147483647 })) });
export class Denied extends Domain.Rejection("Denied", {}) {}
export class StatusChanged extends Domain.Event("StatusChanged", { status: Schema.String }) {}
export class HoldChanged extends Domain.Event("HoldChanged", { held: Schema.Boolean }) {}
export class Shipped extends Domain.Event("Shipped", { quantity: Schema.Int }) {}

export class Move extends Domain.Command("Move", {
  input: { id: Schema.String, action: Action },
  events: [StatusChanged, HoldChanged], rejects: [Denied]
}) {}

export class Ship extends Domain.Command("Ship", {
  input: { id: Schema.String, quantity: Schema.Int },
  events: [Shipped], rejects: [Denied]
}) {}

function move(order: State, { action }: Move) {
  switch (action) {
    case "submit":
      return order.status === "Draft" ? [new StatusChanged({ status: "Submitted" })] : new Denied();
    case "cancel":
      return ["Draft", "Cancelled"].includes(order.status) ? [new StatusChanged({ status: "Cancelled" })] : new Denied();
    case "pack":
    case "unpack":
      return ["Submitted", "Packed"].includes(order.status)
        ? [new StatusChanged({ status: action === "pack" ? "Packed" : "Submitted" })] : new Denied();
    case "hold":
    case "release":
      return order.status === "Packed" ? [new HoldChanged({ held: action === "hold" })] : new Denied();
  }
}

function ship(order: State, { quantity }: Ship) {
  return order.status === "Packed" && !order.held && quantity > 0 && quantity <= order.remaining
    ? [new Shipped({ quantity })] : new Denied();
}

const evolve = {
  StatusChanged: (order: State, event: StatusChanged) => ({ ...order, status: event.status }),
  HoldChanged: (order: State, event: HoldChanged) => ({ ...order, held: event.held }),
  Shipped: (order: State, event: Shipped) => {
    const remaining = order.remaining - event.quantity;
    return { ...order, remaining, status: remaining ? "Packed" : "Shipped" };
  }
};

export class Shipment extends Domain.Aggregate("Shipment", {
  id: Schema.String, state: Shipping, commands: [Move, Ship],
  initial: { status: "Draft", held: false, remaining: 1 },
  keyOf: command => command.id,
  decide: { Move: move, Ship: ship },
  evolve
}) {}

export class Fulfillment extends Domain.Model("Fulfillment", { aggregates: [Shipment] }) {}

// The host stores a snapshot in the inherited orders row, under a row lock.
export function change(order: Order, action: string, body: unknown): Order | number {
  const { id } = order;
  if (action === "shipping") return order;
  if (action === "ship") {
    if (!Schema.is(Quantity)(body)) return 400;
    const result = ship(order, new Ship({ id, quantity: body.quantity }));
    if (result instanceof Denied) return 409;
    return { ...evolve.Shipped(order, result[0]), id };
  }
  if (!Schema.is(Action)(action)) return 404;
  const result = move(order, new Move({ id, action }));
  if (result instanceof Denied) return 409;
  const event = result[0];
  return event instanceof StatusChanged
    ? { ...evolve.StatusChanged(order, event), id }
    : { ...evolve.HoldChanged(order, event), id };
}
