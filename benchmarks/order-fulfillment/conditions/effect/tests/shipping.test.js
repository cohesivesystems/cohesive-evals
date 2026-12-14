import { parseBody } from "../dist/input.js";
import assert from "node:assert/strict";
import test from "node:test";
import { change } from "../dist/order.js";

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
