import assert from "node:assert/strict";
import test from "node:test";
import { ship } from "../dist/order.js";

const packed = { id: "example", status: "Packed", remaining: 3, held: false };

test("held orders cannot ship", () => {
  assert.equal(ship({ ...packed, held: true }, 1), 409);
});

test("ordinary shipping respects the remaining quantity", () => {
  assert.equal(ship(packed, 4), 409);
  assert.equal(ship(packed, 1).remaining, 2);
  assert.equal(ship(packed, 3).status, "Shipped");
});
