import test from "node:test";
import * as Domain from "@alchemy.run/domain";
import { Story } from "@alchemy.run/domain/Story";
import { Effect } from "effect";
import { Reservation, Reserve, Requested, Confirm, Confirmed, Conflict } from "../dist/partner.js";

class Decisions extends Domain.Model("Decisions", { aggregates: [Reservation] }) {}

test("a route change cannot replace a pending intent or its receipt", async () => {
  const id = "order";
  const ref = Reservation.ref(id);
  const first = { key: "one", provider: "South", sku: "part", quantity: 2 };
  const retry = { ...first, id, key: "two", provider: "North" };
  const confirmation = { id, key: first.key, reference: "original" };
  await Effect.runPromise(Story.make(Decisions)(
    Story.when(new Reserve({ id, ...first })),
    Story.then(ref, new Requested(first)),
    Story.when(new Reserve(retry)),
    Story.state(ref, { intent: first, reference: null }),
    Story.when(new Reserve({ ...retry, quantity: 1 })),
    Story.rejected(new Conflict()),
    Story.when(new Confirm({ ...confirmation, key: retry.key })),
    Story.rejected(new Conflict()),
    Story.when(new Confirm(confirmation)),
    Story.then(ref, new Confirmed({ reference: "original" })),
    Story.when(new Confirm({ ...confirmation, reference: "changed" })),
    Story.rejected(new Conflict()),
    Story.when(new Reserve(retry)),
    Story.state(ref, { intent: first, reference: "original" })
  ));
});
