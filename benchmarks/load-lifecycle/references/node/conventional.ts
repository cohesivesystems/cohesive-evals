import { isDeepStrictEqual } from "node:util";
import type { Request, Reply, Entry, Row } from "./server.js";

type State = {
  drivers: string[];
  decisions: { request: Request; reply: Reply }[];
  loads: Row[];
  search: Row[];
  history: Entry[];
};

export function initial(): State {
  return { drivers: ["D"], decisions: [], loads: [], search: [], history: [] };
}

function change(state: State, c: Request, row?: Row): Row | undefined {
  if (c.op === "Create") {
    if (row || c.start >= c.end || c.units < 1 || c.units > 1_000_000) return;
    return { load: c.load, units: c.units, start: c.start, end: c.end,
      delivered: 0, remaining: c.units, status: "Open", revision: 1 };
  }
  if (!row) return;
  const next = { ...row, revision: row.revision + 1 };
  switch (c.op) {
    case "Assign":
      if (row.status !== "Open" || !state.drivers.includes(c.driver)) return;
      if (state.loads.some(x => x.vehicle === c.vehicle && x.status !== "Delivered"
        && row.start < x.end && row.end > x.start)) return;
      return { ...next, status: "Assigned", driver: c.driver, vehicle: c.vehicle };
    case "Dispatch":
      if (row.status !== "Assigned" || !state.drivers.includes(row.driver!)) return;
      return { ...next, status: "InTransit" };
    case "Complete":
      if (row.status !== "InTransit") return;
      return { ...next, status: "Delivered", delivered: row.units, remaining: 0 };
    // BEGIN PARTIAL
    case "RecordDelivery":
      if (row.status !== "InTransit" || c.units < 1 || c.units > row.remaining) return;
      return { ...next, status: c.units === row.remaining ? "Delivered" : "InTransit",
        delivered: row.delivered + c.units, remaining: row.remaining - c.units };
    // END PARTIAL
  }
}

export function handle(state: State, request: Request): Reply {
  const { op, id, load, driver } = request;
  if (op === "Qualify") {
    state.drivers = state.drivers.filter(d => d !== driver);
    if (request.enabled) state.drivers.push(driver);
    return { result: "OK" };
  }
  const seen = state.decisions.find(d => d.request.id === id);
  if (seen) return isDeepStrictEqual(seen.request, request) ? seen.reply : { result: "Conflict" };
  const prior = state.loads.find(x => x.load === load);
  const next = change(state, request, prior);
  let reply: Reply = { result: "Rejected" };
  if (next) {
    const revision = next.revision;
    state.loads = [...state.loads.filter(x => x.load !== load), next];
    state.search = [...state.search.filter(x => x.load !== load), { ...next }];
    state.history.push({ id, load, op, revision, units: next.delivered - (prior?.delivered ?? 0) });
    reply = { result: "Accepted", revision };
  }
  state.decisions.push({ request, reply });
  return reply;
}

export function observe(state: State) {
  return { loads: state.loads, search: state.search, history: state.history };
}
