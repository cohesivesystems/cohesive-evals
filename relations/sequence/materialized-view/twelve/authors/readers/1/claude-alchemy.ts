import type { Client } from "pg";
import type { Db } from "mongodb";

type Row = { Id: string; LoadId?: string };
export type Change = { kind: string; before: Row | null; after: Row | null };
type Load = { id: string; reference: string; carrier_id: string | null; customer_id: string | null; equipment_id: string | null };
type Stop = { id: string; load_id: string; sequence: number; facility_id: string | null };
type Item = { Id: string; Name: string };
type Child = { id: string; load_id: string; name: string };
export type Header = { Id: string; Reference: string; CarrierName: string | null; CustomerName: string | null;
  EquipmentType: string | null; Preferences: string | null; Profile: string | null };
export type Collections = { Stops: readonly { Id: string; Sequence: number; FacilityName: string | null }[];
  Shipments: readonly Item[]; Events: readonly Item[]; Notes: readonly Item[] };
export type Project = (header: Header, children: Collections) => Header & Collections;

const reverse = new Map([
  ["Facility", "select distinct s.load_id as id from stops s join loads l on l.id=s.load_id where s.facility_id=$1 and s.load_id>$2 order by s.load_id LIMIT $3"],
  ["Carrier", "select id from loads where carrier_id=$1 and id>$2 order by id LIMIT $3"],
  ["Profile", "select id from loads where carrier_id=$1 and id>$2 order by id LIMIT $3"],
  ["Customer", "select id from loads where customer_id=$1 and id>$2 order by id LIMIT $3"],
  ["Preferences", "select id from loads where customer_id=$1 and id>$2 order by id LIMIT $3"],
  ["Equipment", "select id from loads where equipment_id=$1 and id>$2 order by id LIMIT $3"],
  ["EquipmentType", "select l.id as id from loads l join equipment e on e.id=l.equipment_id where e.type_id=$1 and l.id>$2 order by l.id LIMIT $3"],
]);
const childKinds: Record<string, string> = { Stop: "stops", Shipment: "shipments", TrackingEvent: "tracking_events", DispatchNote: "dispatch_notes" };

function bounded<T>(rows: T[]) {
  if (rows.length > 100) throw new Error("Exceeded source row limit.");
  return rows;
}

function group<T extends { load_id: string }, U>(rows: T[], convert: (row: T) => U) {
  const groups = new Map<string, U[]>();
  for (const row of rows) {
    const list = groups.get(row.load_id) ?? [];
    list.push(convert(row));
    groups.set(row.load_id, list);
  }
  return (id: string) => groups.get(id) ?? [];
}

export class Store {
  constructor(readonly sql: Client, readonly db: Db, readonly name: string, readonly size: number,
    readonly project: Project = (header, children) => ({ ...header, ...children })) {}

  async initialize() {
    await this.sql.query(`
      create table if not exists builds(
        id uuid primary key default gen_random_uuid(), name text not null, last_root text);
      create unique index if not exists build_state on builds(name,(last_root is null));
      create table if not exists documents(
        scope uuid references builds on delete cascade, root text, body jsonb not null,
        primary key(scope,root))`);
  }

  async transaction(work: () => Promise<void>) {
    await this.sql.query("begin");
    try {
      await work();
      await this.sql.query("commit");
    } catch (error) {
      await this.sql.query("rollback");
      throw error;
    }
  }

  async published(): Promise<string> {
    const { rows } = await this.sql.query("select id from builds where name=$1 and last_root is null", [this.name]);
    if (!rows.length) throw new Error("No published view: initial backfill required");
    return rows[0].id;
  }

  async get(id: string) {
    const { rows } = await this.sql.query("select body from documents where scope=$1 and root=$2", [await this.published(), id]);
    return rows[0]?.body ?? null;
  }

  async start() {
    const result = await this.sql.query<{id:string; last_root:string}>(`
      insert into builds(name,last_root) values($1,'')
      on conflict(name,(last_root is null)) do update set name=excluded.name
      returning id,last_root`, [this.name]);
    return result.rows[0];
  }

  async scan(cursor: string) {
    const result = await this.sql.query<{id:string}>("select id from loads where id>$1 order by id LIMIT $2", [cursor, this.size]);
    return result.rows.map(row => row.id);
  }

  async checkpoint(scope: string, ids: string[]) {
    await this.transaction(async () => {
      await this.replace(scope, ids);
      await this.sql.query("update builds set last_root=$2 where id=$1", [scope, ids.at(-1)]);
    });
  }

  async publish(scope: string) {
    await this.transaction(async () => {
      await this.sql.query("delete from builds where name=$1 and last_root is null", [this.name]);
      await this.sql.query("update builds set last_root=null where id=$1", [scope]);
    });
  }

  async *owners({ kind, before, after }: Change) {
    const row = after ?? before;
    if (!row) throw new Error("Missing change");
    if (kind === "Load" || childKinds[kind]) {
      const ids = [...new Set([before, after].flatMap(r => r ? [kind === "Load" ? r.Id : r.LoadId] : []))]
        .filter((x): x is string => typeof x === "string" && x !== "").sort();
      for (let i = 0; i < ids.length; i += this.size) yield ids.slice(i, i + this.size);
    } else {
      const query = reverse.get(kind);
      if (!query) throw new Error("Unsupported change");
      let cursor = "";
      while (true) {
        const result = await this.sql.query<{id:string}>(query, [row.Id, cursor, this.size]);
        if (!result.rows.length) return;
        yield result.rows.map(r => r.id);
        cursor = result.rows.at(-1)!.id;
        if (result.rows.length < this.size) return;
      }
    }
  }

  async names(collection: string, keys: (string | null)[]) {
    const ids = [...new Set(keys.filter((key): key is string => key !== null && key !== undefined))];
    if (!ids.length) return new Map<string,string | null>();
    const rows = await this.db.collection<{_id:string; Name:string | null}>(collection)
      .find({ _id: { $in: ids } }).limit(101).toArray();
    return new Map(bounded(rows).map(r => [r._id, r.Name ?? null]));
  }

  async lookup(table: string, ids: (string | null)[]) {
    const keys = [...new Set(ids.filter((x): x is string => x !== null))];
    if (!keys.length) return [] as { id: string; name: string | null; type_id?: string | null }[];
    const cols = table === "equipment" ? "id,type_id" : "id,name";
    return (await this.sql.query(`select ${cols} from ${table} where id=ANY($1)`, [keys])).rows;
  }

  async child(table: string, owners: string[]): Promise<Child[]> {
    if (!owners.length) return [];
    return bounded((await this.sql.query<Child>(
      `select id,load_id,name from ${table} where load_id=ANY($1) order by id collate "C" LIMIT 101`, [owners])).rows);
  }

  async replace(scope: string, ids: string[]) {
    const { rows } = await this.sql.query<Load>(
      "select id,reference,carrier_id,customer_id,equipment_id from loads where id=ANY($1) order by id", [ids]);
    const owners = rows.map(l => l.id);
    const stops = owners.length ? bounded((await this.sql.query<Stop>(
      "select id,load_id,sequence,facility_id from stops where load_id=ANY($1) order by sequence,id collate \"C\" LIMIT 101",
      [owners])).rows) : [];
    const shipments = await this.child("shipments", owners);
    const events = await this.child("tracking_events", owners);
    const notes = await this.child("dispatch_notes", owners);
    const carriers = new Map((await this.lookup("carriers", rows.map(l => l.carrier_id))).map(r => [r.id, r.name ?? null]));
    const customers = new Map((await this.lookup("customers", rows.map(l => l.customer_id))).map(r => [r.id, r.name ?? null]));
    const equipment = new Map((await this.lookup("equipment", rows.map(l => l.equipment_id))).map(r => [r.id, r.type_id ?? null]));
    const types = new Map((await this.lookup("equipment_types", [...equipment.values()])).map(r => [r.id, r.name ?? null]));
    const facilities = await this.names("facilities", stops.map(s => s.facility_id));
    const preferences = await this.names("preferences", rows.flatMap(l => l.customer_id !== null && customers.has(l.customer_id) ? [l.customer_id] : []));
    const profiles = await this.names("profiles", rows.flatMap(l => l.carrier_id !== null && carriers.has(l.carrier_id) ? [l.carrier_id] : []));
    const visits = group(stops, s => ({ Id: s.id, Sequence: s.sequence, FacilityName: s.facility_id !== null && facilities.has(s.facility_id) ? s.facility_id : null }));
    const item = (c: Child) => ({ Id: c.id, Name: c.name });
    const ships = group(shipments, item), evs = group(events, item), nts = group(notes, item);
    const docs = rows.map(l => {
      const typeId = l.equipment_id === null ? null : equipment.get(l.equipment_id) ?? null;
      return this.project({
        Id: l.id, Reference: l.reference,
        CarrierName: l.carrier_id === null ? null : carriers.get(l.carrier_id) ?? null,
        CustomerName: l.customer_id === null ? null : customers.get(l.customer_id) ?? null,
        EquipmentType: typeId === null ? null : types.get(typeId) ?? null,
        Preferences: l.customer_id === null ? null : preferences.get(l.customer_id) ?? null,
        Profile: l.carrier_id === null ? null : profiles.get(l.carrier_id) ?? null,
      }, { Stops: visits(l.id), Shipments: ships(l.id), Events: evs(l.id), Notes: nts(l.id) });
    });
    await this.sql.query("DELETE FROM documents WHERE scope=$1 AND root=ANY($2)", [scope, ids]);
    if (docs.length) await this.sql.query("INSERT INTO documents SELECT $1::uuid, doc->>'Id', doc FROM jsonb_array_elements($2::jsonb) doc",
      [scope, JSON.stringify(docs)]);
  }
}

import { Context, Effect } from "effect";

class Database extends Context.Service<Database, Store>()("LoadSearch/Database") {}

// Preserve PostgreSQL errors, including the scorer's injected SQLSTATE.
async function execute<A>(store: Store, task: Effect.Effect<A, unknown, Database>) {
  const result = await Effect.runPromise(task.pipe(Effect.provideService(Database, store), Effect.result));
  if (result._tag === "Failure") throw result.failure;
  return result.success;
}

const attempt = <A>(work: () => Promise<A>) => Effect.tryPromise({ try: work, catch: error => error });

const rebuild = Effect.gen(function* () {
  const db = yield* Database;
  const { id, last_root } = yield* attempt(() => db.start());
  let cursor = last_root;
  while (true) {
    const ids = yield* attempt(() => db.scan(cursor));
    if (!ids.length) break;
    yield* attempt(() => db.checkpoint(id, ids));
    cursor = ids.at(-1)!;
    if (ids.length < db.size) break;
  }
  yield* attempt(() => db.publish(id));
});

const refresh = (change: Change) => Effect.gen(function* () {
  const db = yield* Database;
  const scope = yield* attempt(() => db.published());
  const pages = db.owners(change);
  while (true) {
    const page = yield* attempt(() => pages.next());
    if (page.done) return;
    yield* attempt(() => db.replace(scope, page.value));
  }
});

export function search(store: Store) {
  return {
    backfill: () => execute(store, rebuild),
    apply: (change: Change) => store.transaction(() => execute(store, refresh(change)))
  };
}

import * as Domain from "@alchemy.run/domain";
import { DateTime, Schema } from "effect";

const text = Schema.String;
const optional = Schema.NullOr(text);
const header = { Id: text, Reference: text, CarrierName: optional, CustomerName: optional, EquipmentType: optional, Preferences: optional, Profile: optional };
const item = Schema.Array(Schema.Struct({ Id: text, Name: text }));
const collections = {
  Stops: Schema.Array(Schema.Struct({ Id: text, Sequence: Schema.Int, FacilityName: optional })),
  Shipments: item, Events: item, Notes: item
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

  initial: { Id: "", Reference: "", CarrierName: null, CustomerName: null, EquipmentType: null, Preferences: null, Profile: null,
    Stops: [], Shipments: [], Events: [], Notes: [] },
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
