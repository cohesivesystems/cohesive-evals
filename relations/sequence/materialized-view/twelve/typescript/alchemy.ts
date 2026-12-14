import * as Domain from "@alchemy.run/domain";
import { DateTime, Schema } from "effect";
import type { Project } from "./store.js";
export { search } from "./effect.js";

const text = Schema.String;
const optional = Schema.NullOr(text);
const header = {
  Id: text, Reference: text, CarrierName: optional, CustomerName: optional,
  EquipmentType: optional, Preferences: optional, Profile: optional
};
const items = Schema.Array(Schema.Struct({ Id: text, Name: text }));
const collections = {
  Stops: Schema.Array(Schema.Struct({ Id: text, Sequence: Schema.Int, FacilityName: optional })),
  Shipments: items, Events: items, Notes: items
};

class HeaderRead extends Domain.Event("HeaderRead", header) {}
class ChildrenRead extends Domain.Event("ChildrenRead", collections) {}
class Capture extends Domain.Command("Capture", {
  input: { root: Schema.Struct(header), children: Schema.Struct(collections) },
  events: [HeaderRead, ChildrenRead], rejects: []
}) {}

// The source is a complete snapshot. Replay both events from an empty view for
// every replacement so a removed child cannot survive from the previous page.
class Snapshot extends Domain.Aggregate("Snapshot", {
  id: text, state: Schema.Boolean, initial: false, commands: [Capture],
  keyOf: command => command.root.Id,
  decide: { Capture: (_, command) => [new HeaderRead(command.root), new ChildrenRead(command.children)] },
  evolve: { HeaderRead: () => false, ChildrenRead: () => true }
}) {}

class LoadSearch extends Domain.View("LoadSearch", {
  from: [Snapshot], key: Snapshot,
  state: Schema.Struct({ ...header, ...collections }),
  initial: { Id: "", Reference: "", CarrierName: null, CustomerName: null, EquipmentType: null,
    Preferences: null, Profile: null, Stops: [], Shipments: [], Events: [], Notes: [] },
  evolve: {
    HeaderRead: (state, { _tag, ...root }) => ({ ...state, ...root }),
    ChildrenRead: (state, { _tag, ...lists }) => ({ ...state, ...lists })
  }
}) {}

export const project: Project = (root, children) => {
  const result = Snapshot.predict(false, new Capture({ root, children }), { now: DateTime.nowUnsafe() });
  if (result._tag !== "Accepted") throw new Error("Snapshot prediction failed");
  const source = Snapshot.ref(root.Id);
  let state: typeof LoadSearch["~state"] | null = null;
  for (const [i, event] of result.events.entries()) {
    const input = { name: "Snapshot" as const, source, envelope: result.envelopes[i] };
    state = LoadSearch.evolve(state, event._tag === "HeaderRead" ? { ...input, event } : { ...input, event });
  }
  if (!state) throw new Error("Missing projected load");
  return state;
};
