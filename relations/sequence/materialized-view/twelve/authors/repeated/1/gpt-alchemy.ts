import type { Client } from "pg";
import type { Db } from "mongodb";

type Row = { Id: string; LoadId?: string };
export type Change = { kind: string; before: Row | null; after: Row | null };
type Load = {
  id: string;
  reference: string;
  carrier: string | null;
  carrier_id: string | null;
  customer: string | null;
  customer_id: string | null;
  equipment_type: string | null;
};
type Stop = { id: string; load_id: string; sequence: number; facility_id: string | null };
type ItemRow = { id: string; load_id: string; name: string };
type Item = { Id: string; Name: string };
export type Header = { Id: string; Reference: string; CarrierName: string | null; CustomerName: string | null;
  EquipmentType: string | null; Preferences: string | null; Profile: string | null };
export type Collections = { Stops: readonly { Id: string; Sequence: number; FacilityName: string | null }[];
  Shipments: readonly Item[]; Events: readonly Item[]; Notes: readonly Item[] };
export type Project = (header: Header, children: Collections) => Header & Collections;

const childKinds = new Set(["Stop", "Shipment", "TrackingEvent", "DispatchNote"]);
const carrierOwners = "select id from loads where carrier_id=$1 and id>$2 order by id";
const customerOwners = "select id from loads where customer_id=$1 and id>$2 order by id";
const reverse = new Map([
  ["Facility", "select distinct s.load_id as id from stops s join loads l on l.id=s.load_id where s.facility_id=$1 and s.load_id>$2 order by s.load_id"],
  ["Carrier", carrierOwners],
  ["Profile", `select l.id from carriers c join loads l on l.carrier_id=c.id
    where c.id=$1 and l.id>$2 order by l.id`],
  ["Customer", customerOwners],
  ["Preferences", `select l.id from customers c join loads l on l.customer_id=c.id
    where c.id=$1 and l.id>$2 order by l.id`],
  ["Equipment", "select id from loads where equipment_id=$1 and id>$2 order by id"],
  ["EquipmentType", `select l.id from equipment e join loads l on l.equipment_id=e.id
    where e.type_id=$1 and l.id>$2 order by l.id`],
]);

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
      try {
        await this.sql.query("rollback");
      } catch {
        // The original failure is the one the caller needs for retry.
      }
      throw error;
    }
  }

  async published(): Promise<string> {
    const { rows } = await this.sql.query("select id from builds where name=$1 and last_root is null", [this.name]);
    if (!rows.length) throw new Error("No published view");
    return rows[0].id;
  }

  async get(id: string) {
    const { rows } = await this.sql.query<{ body: Header & Collections | null }>(`
      select d.body from builds b left join documents d on d.scope=b.id and d.root=$2
      where b.name=$1 and b.last_root is null`, [this.name, id]);
    if (!rows.length) throw new Error("No published view");
    return rows[0].body;
  }

  async start() {
    const result = await this.sql.query<{id:string; last_root:string}>(`
      insert into builds(name,last_root) values($1,'')
      on conflict(name,(last_root is null)) do update set name=excluded.name
      returning id,last_root`, [this.name]);
    return result.rows[0];
  }

  async scan(cursor: string) {
    const result = await this.sql.query<{id:string}>("select id from loads where id>$1 order by id limit $2", [cursor, this.size]);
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
    const images = [before, after].filter(row => row !== null);
    if (!images.length) throw new Error("Missing change");
    if (kind === "Load" || childKinds.has(kind)) {
      const ids = [...new Set(images.map(row => {
        const id = kind === "Load" ? row.Id : row.LoadId;
        if (id === undefined) throw new Error("Missing LoadId");
        return id;
      }))];
      for (let i = 0; i < ids.length; i += this.size) yield ids.slice(i, i + this.size);
      return;
    }

    const query = reverse.get(kind);
    if (!query) throw new Error("Unsupported change");
    const [first, second] = new Set(images.map(row => row.Id));
    if (second === undefined) {
      yield* this.reversePages(query, first);
      return;
    }

    // If a lookup ID changed, merge the two ordered owner streams.
    const left = this.reverseRoots(query, first);
    const right = this.reverseRoots(query, second);
    let a = await left.next();
    let b = await right.next();
    let page: string[] = [];
    while (!a.done || !b.done) {
      const id = b.done || (!a.done && a.value < b.value) ? a.value! : b.value;
      page.push(id);
      if (page.length === this.size) {
        yield page;
        page = [];
      }
      if (!a.done && a.value === id) a = await left.next();
      if (!b.done && b.value === id) b = await right.next();
    }
    if (page.length) yield page;
  }

  async *reversePages(query: string, key: string) {
    let cursor = "";
    while (true) {
      const { rows } = await this.sql.query<{ id: string }>(query + " limit $3", [key, cursor, this.size]);
      if (!rows.length) return;
      yield rows.map(row => row.id);
      cursor = rows.at(-1)!.id;
    }
  }

  async *reverseRoots(query: string, key: string): AsyncGenerator<string, undefined> {
    for await (const page of this.reversePages(query, key)) yield* page;
  }

  async names(collection: string, keys: (string | null)[]) {
    const ids = [...new Set(keys.filter(key => key !== null))];
    if (!ids.length) return new Map<string,string>();
    const rows = await this.db.collection<{_id:string; Name:string}>(collection)
      .find({ _id: { $in: ids } }).limit(101).toArray();
    return new Map(bounded(rows).map(r => [r._id, r.Name]));
  }

  async items(table: "shipments" | "tracking_events" | "dispatch_notes", owners: string[]) {
    const rows = owners.length ? (await this.sql.query<ItemRow>(`
      select id,load_id,name from ${table} where load_id=any($1) order by id collate "C" limit 101`, [owners])).rows : [];
    return group(bounded(rows), row => ({ Id: row.id, Name: row.name }));
  }

  async replace(scope: string, ids: string[]) {
    const { rows } = await this.sql.query<Load>(`
      select l.id,l.reference,c.name as carrier,c.id as carrier_id,
        cu.name as customer,cu.id as customer_id,et.name as equipment_type
      from loads l
      left join carriers c on c.id=l.carrier_id
      left join customers cu on cu.id=l.customer_id
      left join equipment e on e.id=l.equipment_id
      left join equipment_types et on et.id=e.type_id
      where l.id=any($1)`, [ids]);
    const owners = rows.map(l => l.id);
    const stops = owners.length ? bounded((await this.sql.query<Stop>(
      "select id,load_id,sequence,facility_id from stops where load_id=any($1) order by sequence,id limit 101",
      [owners])).rows) : [];
    const shipments = await this.items("shipments", owners);
    const events = await this.items("tracking_events", owners);
    const notes = await this.items("dispatch_notes", owners);
    const facilities = await this.names("facilities", stops.map(s => s.facility_id));
    const preferences = await this.names("preferences", rows.map(l => l.customer_id));
    const profiles = await this.names("profiles", rows.map(l => l.carrier_id));
    const visits = group(stops, s => ({
      Id: s.id,
      Sequence: s.sequence,
      FacilityName: s.facility_id === null ? null : facilities.get(s.facility_id) ?? null
    }));
    const docs = rows.map(l => this.project({
      Id: l.id,
      Reference: l.reference,
      CarrierName: l.carrier,
      CustomerName: l.customer,
      EquipmentType: l.equipment_type,
      Preferences: l.customer_id === null ? null : preferences.get(l.customer_id) ?? null,
      Profile: l.carrier_id === null ? null : profiles.get(l.carrier_id) ?? null
    }, { Stops: visits(l.id), Shipments: shipments(l.id), Events: events(l.id), Notes: notes(l.id) }));
    await this.sql.query("delete from documents where scope=$1 and root=any($2)", [scope, ids]);
    await this.sql.query("INSERT INTO documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc",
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
const header = {
  Id: text, Reference: text, CarrierName: optional, CustomerName: optional,
  EquipmentType: optional, Preferences: optional, Profile: optional
};
const items = Schema.Array(Schema.Struct({ Id: text, Name: text }));
const collections = {
  Stops: Schema.Array(Schema.Struct({ Id: text, Sequence: Schema.Int, FacilityName: optional })),
  Shipments: items,
  Events: items,
  Notes: items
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

  initial: {
    Id: "", Reference: "", CarrierName: null, CustomerName: null,
    EquipmentType: null, Preferences: null, Profile: null,
    Stops: [], Shipments: [], Events: [], Notes: []
  },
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
