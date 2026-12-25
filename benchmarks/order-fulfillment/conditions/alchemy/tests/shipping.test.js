import { parseBody } from "../dist/input.js";
import assert from "node:assert/strict";
import test from "node:test";
import { change } from "../dist/order.js";
import { Story } from "@alchemy.run/domain/Story";
import { Effect } from "effect";
import { Fulfillment, Shipment, Ship, Denied, Move, HoldChanged, StatusChanged, Shipped } from "../dist/order.js";

const ship = (order, quantity) => change(order, "ship", { quantity });
const packed = { id: "example", status: "Packed", remaining: 3, held: false };

test("held orders cannot ship", () => {
  assert.equal(ship({ ...packed, held: true }, 1), 409);
});

test("ordinary shipping respects the remaining quantity", () => {
  assert.equal(ship(packed, 4), 409);
  assert.equal(ship(packed, 1).remaining, 2);
  assert.equal(ship(packed, 3).status, "Shipped");
});

test("numeric input accepts integral exponents without rounding fractions", () => {
  for (const token of ["1", "1.0", "10e-1", "0.01e2"]) {
    assert.equal(parseBody(`{"maxPerOrder":${token}}`).maxPerOrder, 1);
  }
  for (const token of ["1.0000000000000000001", "1e-999", "1e999", "0.1"]) {
    assert.equal(parseBody(`{"maxPerOrder":${token}}`).maxPerOrder, null);
  }
});

test("the aggregate rejects a held shipment and records it once released", async () => {
  const story = Story.make(Fulfillment);
  const order = Shipment.ref("example");
  const id = order.id;
  await Effect.runPromise(story(
    Story.when(new Move({ id, action: "submit" })),
    Story.then(order, new StatusChanged({ status: "Submitted" })),
    Story.when(new Move({ id, action: "pack" })),
    Story.then(order, new StatusChanged({ status: "Packed" })),
    Story.when(new Move({ id, action: "hold" })),
    Story.then(order, new HoldChanged({ held: true })),
    Story.when(new Ship({ id, quantity: 1 })),
    Story.rejected(new Denied()),
    Story.when(new Move({ id, action: "release" })),
    Story.then(order, new HoldChanged({ held: false })),
    Story.when(new Ship({ id, quantity: 1 })),
    Story.then(order, new Shipped({ quantity: 1 })),
    Story.state(order, { remaining: 0, status: "Shipped" })
  ));
});
