import * as Domain from "@alchemy.run/domain";
import { type Context, Effect, Layer, Schedule, Schema } from "effect";
import type { FastifyInstance } from "fastify";
import type pg from "pg";
import { randomUUID } from "node:crypto";
import { Quantity, Shipment } from "./order.js";

const fields = { sku: Schema.String, quantity: Quantity.fields.quantity };
const request = { key: Schema.String, ...fields };
const Intent = Schema.Struct(request);
const receipt = { reference: Schema.String };
const Body = Schema.Struct(fields);

export class Requested extends Domain.Event("Requested", request) {}
export class Confirmed extends Domain.Event("Confirmed", receipt) {}
export class Conflict extends Domain.Rejection("ReservationConflict", {}) {}
export class Reserve extends Domain.Command("Reserve", {
  input: { id: Schema.String, ...request }, events: [Requested], rejects: [Conflict]
}) {}
export class Confirm extends Domain.Command("Confirm", {
  input: { id: Schema.String, key: Schema.String, ...receipt }, events: [Confirmed], rejects: [Conflict]
}) {}

export class Reservation extends Domain.Aggregate("Reservation", {
  id: Schema.String, commands: [Reserve, Confirm],
  state: Schema.Struct({ intent: Schema.NullOr(Intent), reference: Schema.NullOr(Schema.String) }),
  initial: { intent: null, reference: null },
  keyOf: command => command.id,
  decide: {
    Reserve: ({ intent }, { key, sku, quantity }) => {
      if (!intent) return [new Requested({ key, sku, quantity })];
      return intent.sku === sku && intent.quantity === quantity ? [] : new Conflict();
    },
    Confirm: (state, { key, reference }) => {
      if (state.intent?.key !== key || !reference) return new Conflict();
      if (state.reference === null) return [new Confirmed({ reference })];
      return state.reference === reference ? [] : new Conflict();
    }
  },
  evolve: {
    Requested: (_, { key, sku, quantity }) => ({ intent: { key, sku, quantity }, reference: null }),
    Confirmed: (state, { reference }) => ({ ...state, reference })
  }
}) {}

class Inventory extends Domain.ExternalSystem("Inventory", {
  reserve: { args: { orderId: Schema.String, ...request }, success: receipt }
}) {}

function reserve(orderId: string, { sku, quantity, key }: typeof Intent.Type) {
  return Effect.promise(async () => {
    const url = "http://127.0.0.1:8181/reservations";
    const options = { signal: AbortSignal.timeout(1000), redirect: "error" as const };
    let response = await fetch(url + "/by-key/" + encodeURIComponent(key), options);
    const submit = response.status === 404;
    if (submit) {
      await response.body?.cancel();
      response = await fetch(url, {
        ...options, method: "POST", headers: { "Content-Type": "application/json", "Idempotency-Key": key },
        body: JSON.stringify({ orderId, sku, quantity })
      });
    }
    if (response.status !== 200 && !(submit && response.status === 201)) {
      await response.body?.cancel();
      throw new Error("Reservation unavailable: " + response.status);
    }
    const { reference } = await response.json();
    if (typeof reference !== "string" || !reference.trim()) throw new Error("Missing receipt");
    return { reference };
  });
}

const liveInventory = Inventory.toLayer(Effect.succeed({
  reserve: ({ orderId, ...intent }) => reserve(orderId, intent)
}));

// Both the event handler and restart path consult the authoritative intent.
function settle<R>(reservations: Context.Service.Shape<typeof Reservation>, id: string,
    submit: (intent: typeof Intent.Type) => Effect.Effect<{ reference: string }, never, R>) {
  return Effect.gen(function* () {
    const { intent, reference } = yield* reservations.get(Reservation.ref(id));
    if (!intent) return false;
    if (reference === null) {
      const result = yield* submit(intent);
      yield* reservations.send(new Confirm({ id, key: intent.key, ...result })).pipe(Effect.orDie);
    }
    return true;
  });
}

const retry = Schedule.spaced("200 millis");
class Deliver extends Domain.Policy("Deliver", { from: Reservation, on: [Requested] }) {}
const delivery = Deliver.toLayer(Effect.gen(function* () {
  const inventory = yield* Inventory;
  const reservations = yield* Reservation;
  return ({ source: { id } }) =>
    settle(reservations, id, intent => inventory.reserve({ orderId: id, ...intent })).pipe(Effect.asVoid);
}), { retry }).pipe(Layer.provide(liveInventory));

class Warehouse extends Domain.Model("Fulfillment", {
  aggregates: [Shipment, Reservation], policies: [Deliver]
}) {}
export const warehouse = Warehouse.layer(delivery);

type Path = { Params: { id: string } };
const path = "/orders/:id/partner-reservation";

type Run = <A>(effect: Effect.Effect<A, never, Context.Service.Identifier<typeof Reservation>>) => Promise<A>;

export async function registerPartner(app: FastifyInstance, db: pg.Pool, run: Run) {
  // A killed policy can leave its outbox lease held for 60s. Index only IDs
  // before admission and recover from aggregate state on this single host.
  await db.query("CREATE TABLE IF NOT EXISTS reservation_members (id text PRIMARY KEY REFERENCES orders)");
  const { rows } = await db.query<{ id: string }>("SELECT id FROM reservation_members");
  void run(Effect.gen(function* () {
    const reservations = yield* Reservation;
    yield* Effect.forEach(rows, ({ id }) => Effect.gen(function* () {
      const done = yield* settle(reservations, id, intent => reserve(id, intent));
      if (done) yield* Effect.promise(() => db.query("DELETE FROM reservation_members WHERE id=$1", [id]));
    }).pipe(Effect.catchDefect(Effect.fail), Effect.retry(retry), Effect.orDie),
    { concurrency: 8, discard: true });
  })).catch(error => app.log.error(error));

  app.post<Path>(path, async ({ params: { id }, body }, reply) => {
    if (!Schema.is(Body)(body) || !body.sku.trim()) return reply.code(400).send();
    if (!(await db.query("SELECT 1 FROM orders WHERE id=$1", [id])).rowCount) return reply.code(404).send();
    await db.query("INSERT INTO reservation_members VALUES ($1) ON CONFLICT DO NOTHING", [id]);
    const command = new Reserve({ id, key: randomUUID(), sku: body.sku, quantity: body.quantity });
    const status = await run(Effect.gen(function* () {
      const reservations = yield* Reservation;
      return yield* reservations.send(command).pipe(
        Effect.as(202), Effect.catchTag("ReservationConflict", () => Effect.succeed(409)));
    }));
    return reply.code(status).send();
  });
  app.get<Path>(path, async ({ params: { id } }, reply) => {
    const state = await run(Effect.gen(function* () {
      const reservations = yield* Reservation;
      return yield* reservations.get(Reservation.ref(id));
    }));
    if (!state.intent) return reply.code(404).send();
    return state.reference === null
      ? { state: "Pending", reference: null, revision: 0 }
      : { state: "Reserved", reference: state.reference, revision: 1 };
  });
}
