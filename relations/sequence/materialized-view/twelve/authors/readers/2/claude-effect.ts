import type { Client } from "pg";
import type { Db } from "mongodb";

type Row = { Id: string; LoadId?: string };
export type Change = { kind: string; before: Row | null; after: Row | null };
type Load = { id: string; reference: string; carrier: string | null };
type Stop = { id: string; load_id: string; sequence: number; facility_id: string };
type Item = { Id: string; Name: string };
export type Header = { Id: string; Reference: string; CarrierName: string | null; CustomerName: string | null;
  EquipmentType: string | null; Preferences: string | null; Profile: string | null };
export type Collections = { Stops: readonly { Id: string; Sequence: number; FacilityName: string | null }[];
  Shipments: readonly Item[]; Events: readonly Item[]; Notes: readonly Item[] };
export type Project = (header: Header, children: Collections) => Header & Collections;

const loadsBy = (column: string) => `select id from loads where ${column}=$1 and id>$2 order by id`;
const reverse = new Map([
  ["Facility", "select distinct s.load_id as id from stops s join loads l on l.id=s.load_id where s.facility_id=$1 and s.load_id>$2 order by s.load_id"],
  ["Carrier", loadsBy("carrier_id")],
  ["Profile", loadsBy("carrier_id")],
  ["Customer", loadsBy("customer_id")],
  ["Preferences", loadsBy("customer_id")],
  ["Equipment", loadsBy("equipment_id")],
  ["EquipmentType", "select l.id from loads l join equipment e on e.id=l.equipment_id where e.type_id=$1 and l.id>$2 order by l.id"],
]);
const byLoad = new Set(["Stop", "Shipment", "TrackingEvent", "DispatchNote"]);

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

type LoadRow = { id: string; reference: string; carrier_id: string | null; customer_id: string | null; equipment_id: string | null };
type Named = { id: string; name: string | null };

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
      try { await this.sql.query("rollback"); } catch { /* keep original error */ }
      throw error;
    }
  }

  async published(): Promise<string> {
    const { rows } = await this.sql.query("select id from builds where name=$1 and last_root is null", [this.name]);
    if (!rows.length) throw new Error("No published view; initial backfill required");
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
    if (!before && !after) throw new Error("Missing change");
    const images = [before, after].filter((r): r is Row => r !== null);
    if (kind === "Load" || byLoad.has(kind)) {
      const key = (r: Row) => kind === "Load" ? r.Id : r.LoadId;
      const ids = [...new Set(images.map(key).filter((v): v is string => typeof v === "string"))];
      for (let i = 0; i < ids.length; i += this.size) yield ids.slice(i, i + this.size);
      return;
    }
    const query = reverse.get(kind);
    if (!query) throw new Error("Unsupported change");
    const keys = [...new Set(images.map(r => r.Id))];
    const seen = new Set<string>();
    for (const key of keys) {
      let cursor = "";
      while (true) {
        const result = await this.sql.query<{id:string}>(query + " limit $3", [key, cursor, this.size]);
        if (!result.rows.length) break;
        cursor = result.rows.at(-1)!.id;
        let ids = result.rows.map(r => r.id);
        if (keys.length > 1) {
          ids = ids.filter(id => !seen.has(id));
          ids.forEach(id => seen.add(id));
        }
        if (ids.length) yield ids;
      }
    }
  }

  async names(collection: string, keys: (string | null | undefined)[]) {
    const ids = [...new Set(keys.filter((key): key is string => key !== null && key !== undefined))];
    if (!ids.length) return new Map<string,string>();
    const rows = await this.db.collection<{_id:string; Name:string}>(collection)
      .find({ _id: { $in: ids } }).limit(101).toArray();
    return new Map(bounded(rows).map(r => [r._id, r.Name]));
  }

  async lookup(table: string, cols: string, keys: (string | null)[]) {
    const ids = [...new Set(keys.filter((k): k is string => k !== null))];
    if (!ids.length) return new Map<string, any>();
    const { rows } = await this.sql.query(`select ${cols} from ${table} where id=any($1)`, [ids]);
    return new Map<string, any>(rows.map(r => [r.id, r]));
  }

  async children(table: string, owners: string[]) {
    return bounded((await this.sql.query<{id:string; load_id:string; name: string | null}>(
      `select id,load_id,name from ${table} where load_id=any($1) order by id limit 101`, [owners])).rows);
  }

  async replace(scope: string, ids: string[]) {
    const { rows } = await this.sql.query<LoadRow>(
      "select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)", [ids]);
    const owners = rows.map(l => l.id);
    let stops: Stop[] = [], ships: any[] = [], events: any[] = [], notes: any[] = [];
    if (owners.length) {
      stops = bounded((await this.sql.query<Stop>(
        "select id,load_id,sequence,facility_id from stops where load_id=any($1) order by sequence,id limit 101",
        [owners])).rows);
      ships = await this.children("shipments", owners);
      events = await this.children("tracking_events", owners);
      notes = await this.children("dispatch_notes", owners);
    }
    const carriers = await this.lookup("carriers", "id,name", rows.map(r => r.carrier_id));
    const customers = await this.lookup("customers", "id,name", rows.map(r => r.customer_id));
    const equipment = await this.lookup("equipment", "id,type_id", rows.map(r => r.equipment_id));
    const types = await this.lookup("equipment_types", "id,name", [...equipment.values()].map(e => e.type_id ?? null));
    const facilities = await this.names("facilities", stops.map(s => s.facility_id));
    const prefs = await this.names("preferences", rows.map(r => r.customer_id !== null && customers.has(r.customer_id) ? r.customer_id : null));
    const profiles = await this.names("profiles", rows.map(r => r.carrier_id !== null && carriers.has(r.carrier_id) ? r.carrier_id : null));
    const visits = group(stops, s => ({ Id: s.id, Sequence: s.sequence, FacilityName: facilities.has(s.facility_id) ? s.facility_id : null }));
    const item = (r: { id: string; name: string | null }) => ({ Id: r.id, Name: r.name as string });
    const shipments = group(ships, item), evs = group(events, item), nts = group(notes, item);
    const docs = rows.map(l => {
      const car = l.carrier_id !== null ? carriers.get(l.carrier_id) : undefined;
      const cus = l.customer_id !== null ? customers.get(l.customer_id) : undefined;
      const eq = l.equipment_id !== null ? equipment.get(l.equipment_id) : undefined;
      const ty = eq && eq.type_id != null ? types.get(eq.type_id) : undefined;
      return this.project({
        Id: l.id, Reference: l.reference ?? null,
        CarrierName: car?.name ?? null,
        CustomerName: cus?.name ?? null,
        EquipmentType: ty?.name ?? null,
        Preferences: cus ? prefs.get(cus.id) ?? null : null,
        Profile: car ? profiles.get(car.id) ?? null : null,
      }, { Stops: visits(l.id), Shipments: shipments(l.id), Events: evs(l.id), Notes: nts(l.id) });
    });
    await this.sql.query("delete from documents where scope=$1 and root=any($2)", [scope, ids]);
    if (docs.length)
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
