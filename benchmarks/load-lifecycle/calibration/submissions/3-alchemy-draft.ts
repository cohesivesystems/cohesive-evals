import * as Domain from "@alchemy.run/domain";
import { DateTime, Schema } from "effect";
import { isDeepStrictEqual } from "node:util";
import type { Request, Reply, Row, Entry } from "./server.js";

class Denied extends Domain.Rejection("Denied", {}) {}
class Created extends Domain.Event("Created", { units: Schema.Int, start: Schema.Int, end: Schema.Int }) {}
class Assigned extends Domain.Event("Assigned", { vehicle: Schema.String, driver: Schema.String }) {}
class Dispatched extends Domain.Event("Dispatched", {}) {}
class Delivered extends Domain.Event("Delivered", { units: Schema.Int }) {}
class Change extends Domain.Command("Change", {
  input: { load: Schema.String, op: Schema.String, units: Schema.Number, start: Schema.Int,
    end: Schema.Int, vehicle: Schema.String, driver: Schema.String, eligible: Schema.Boolean },
  events: [Created, Assigned, Dispatched, Delivered], rejects: [Denied]
}) {}

const Shipment = Schema.Struct({
  start: Schema.Int, end: Schema.Int, units: Schema.Int, delivered: Schema.Int,
  status: Schema.String, vehicle: Schema.optional(Schema.String), driver: Schema.optional(Schema.String)
});
type State = typeof Shipment.Type;
const empty: State = { status: "Missing", units: 0, delivered: 0, start: 0, end: 0 };
const evolve = {
  Created: (_: State, e: Created) => ({ ...empty, units: e.units, start: e.start, end: e.end, status: "Open" }),
  Assigned: (s: State, e: Assigned) => ({ ...s, driver: e.driver, vehicle: e.vehicle, status: "Assigned" }),
  Dispatched: (s: State) => ({ ...s, status: "InTransit" }),
  Delivered: (s: State, e: Delivered) => ({ ...s, delivered: s.delivered + e.units,
    status: s.delivered + e.units === s.units ? "Delivered" : "InTransit" })
};

class Load extends Domain.Aggregate("Load", {
  id: Schema.String, state: Shipment, initial: empty, commands: [Change], keyOf: c => c.load,
  evolve,
  decide: {
    Change: (s, c) => {
      switch (c.op) {
        case "Create":
          if (s.status === "Missing" && Number.isInteger(c.units) && c.units > 0 && c.units <= 1_000_000 && c.start < c.end)
            return [new Created({ units: c.units, start: c.start, end: c.end })];
          break;
        case "Assign":
          if (s.status === "Open" && c.eligible)
            return [new Assigned({ vehicle: c.vehicle, driver: c.driver })];
          break;
        case "Dispatch":
          if (s.status === "Assigned" && c.eligible) return [new Dispatched()];
          break;
        case "Complete":
          if (s.status === "InTransit") return [new Delivered({ units: s.units - s.delivered })];
          break;
        case "RecordDelivery":
          if (s.status === "InTransit" && Number.isInteger(c.units) && c.units > 0 && c.units <= s.units - s.delivered)
            return [new Delivered({ units: c.units })];
          break;
      }
      return new Denied();
    }
  }
}) {}

type Event = Created | Assigned | Dispatched | Delivered;
type Journal = {
  qualified: string[];
  receipts: { command: Request; reply: Reply }[];
  records: { entry: Entry; event: Event }[];
  search: Row[];
};
export function initial(): Journal {
  return { qualified: ["D"], receipts: [], records: [], search: [] };
}

function replay(journal: Journal, load: string) {
  let state = empty;
  let revision = 0;
  for (const { entry, event } of journal.records) {
    if (entry.load !== load) continue;
    revision++;
    switch (event._tag) {
      case "Created": state = evolve.Created(state, event); break;
      case "Assigned": state = evolve.Assigned(state, event); break;
      case "Dispatched": state = evolve.Dispatched(state); break;
      case "Delivered": state = evolve.Delivered(state, event); break;
    }
  }
  return { state, revision };
}

function project(load: string, state: State, revision: number): Row {
  return { load, ...state, revision, remaining: state.units - state.delivered };
}

export function handle(j: Journal, command: Request): Reply {
  const { load, id, op, vehicle, driver } = command;
  if (op === "Qualify") {
    j.qualified = j.qualified.filter(d => d !== driver);
    if (command.enabled) j.qualified.push(driver);
    return { result: "OK" };
  }
  const prior = j.receipts.find(r => r.command.id === id);
  if (prior) return isDeepStrictEqual(command, prior.command) ? prior.reply : { result: "Conflict" };
  const { state, revision } = replay(j, load);
  const eligible = op === "Dispatch" ? j.qualified.includes(state.driver!)
    : j.qualified.includes(driver) && !j.search.some(r => r.vehicle === vehicle && r.remaining > 0
      && r.start < state.end && state.start < r.end);
  const change = new Change({ load, op, vehicle: vehicle ?? "", driver: driver ?? "", eligible,
    units: command.units ?? 0, start: command.start ?? 0, end: command.end ?? 0 });
  const outcome = Load.predict(state, change, { now: DateTime.nowUnsafe(), commandId: id, version: revision });
  if (outcome._tag === "Unpredictable") throw new Error(String(outcome.cause));
  let reply: Reply = { result: "Rejected" };
  if (outcome._tag === "Accepted") {
    const [event] = outcome.events;
    const [{ seq, commandId }] = outcome.envelopes;
    const units = event._tag === "Delivered" ? event.units : 0;
    j.records.push({ event, entry: { load, op, id: commandId, revision: seq, units } });
    j.search = [...j.search.filter(x => x.load !== load), project(load, outcome.state, seq)];
    reply = { result: "Accepted", revision: seq };
  }
  j.receipts.push({ command, reply });
  return reply;
}

export function observe(j: Journal) {
  const ids = new Set(j.records.map(r => r.entry.load));
  const loads = Array.from(ids, id => {
    const { state, revision } = replay(j, id);
    return project(id, state, revision);
  });
  return { loads, search: j.search, history: j.records.map(r => r.entry) };
}
