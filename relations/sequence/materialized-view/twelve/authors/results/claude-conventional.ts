import type { Client } from "pg";
import type { Db } from "mongodb";

type Row = { Id: string; LoadId?: string };
export type Change = { kind: string; before: Row | null; after: Row | null };
type LoadRow = { id: string; reference: string; carrier_key: string | null; carrier: string | null;
  customer_key: string | null; customer: string | null; equipment_type: string | null };
type Stop = { id: string; load_id: string; sequence: number; facility_id: string };
type Item = { Id: string; Name: string };
export type Header = { Id: string; Reference: string; CarrierName: string | null; CustomerName: string | null;
  EquipmentType: string | null; Preferences: string | null; Profile: string | null };
export type Collections = { Stops: readonly { Id: string; Sequence: number; FacilityName: string | null }[];
  Shipments: readonly Item[]; Events: readonly Item[]; Notes: readonly Item[] };
export type Project = (header: Header, children: Collections) => Header & Collections;

const reverse = new Map([
  ["Facility", "select distinct s.load_id as id from stops s join loads l on l.id=s.load_id where s.facility_id=$1 and s.load_id>$2 order by s.load_id limit $3"],
  ["Carrier", "select id from loads where carrier_id=$1 and id>$2 order by id limit $3"],
  ["Profile", "select id from loads where carrier_id=$1 and id>$2 order by id limit $3"],
  ["Customer", "select id from loads where customer_id=$1 and id>$2 order by id limit $3"],
  ["Preferences", "select id from loads where customer_id=$1 and id>$2 order by id limit $3"],
  ["Equipment", "select id from loads where equipment_id=$1 and id>$2 order by id limit $3"],
  ["EquipmentType", "select l.id from loads l join equipment e on e.id=l.equipment_id where e.type_id=$1 and l.id>$2 order by l.id limit $3"],
]);
const children = new Set(["Stop", "Shipment", "TrackingEvent", "DispatchNote"]);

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

type Doc = Header & Collections;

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
    if (!rows.length) throw new Error("No published view: initial backfill has not completed");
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
    const docs = await this.build(ids);
    await this.transaction(async () => {
      await this.write(scope, ids, docs);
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
    if (kind === "Load" || children.has(kind)) {
      const pick = (r: Row) => kind === "Load" ? r.Id : r.LoadId;
      const ids = [...new Set([before, after].flatMap(r => r && pick(r) != null ? [pick(r)!] : []))];
      for (let i = 0; i < ids.length; i += this.size) yield ids.slice(i, i + this.size);
    } else {
      const query = reverse.get(kind);
      if (!query) throw new Error("Unsupported change: " + kind);
      const keys = [...new Set([before, after].flatMap(r => r ? [r.Id] : []))];
      const seen = new Set<string>();
      for (const key of keys) {
        let cursor = "";
        while (true) {
          const result = await this.sql.query<{id:string}>(query, [key, cursor, this.size]);
          if (!result.rows.length) break;
          const ids = result.rows.map(r => r.id).filter(id => !seen.has(id));
          ids.forEach(id => seen.add(id));
          if (ids.length) yield ids;
          cursor = result.rows.at(-1)!.id;
        }
      }
    }
  }

  async names(collection: string, keys: (string | null)[]) {
    const ids = [...new Set(keys.filter((key): key is string => key !== null))];
    if (!ids.length) return new Map<string,string | null>();
    const rows = await this.db.collection<{_id:string; Name:string}>(collection)
      .find({ _id: { $in: ids } }).limit(101).toArray();
    return new Map(bounded(rows).map(r => [r._id, r.Name ?? null] as [string, string | null]));
  }

  async build(ids: string[]): Promise<Doc[]> {
    const { rows } = await this.sql.query<LoadRow>(`
      select l.id, l.reference, ca.id as carrier_key, ca.name as carrier,
        cu.id as customer_key, cu.name as customer, et.name as equipment_type
      from loads l
      left join carriers ca on ca.id=l.carrier_id
      left join customers cu on cu.id=l.customer_id
      left join equipment e on e.id=l.equipment_id
      left join equipment_types et on et.id=e.type_id
      where l.id=any($1) order by l.id`, [ids]);
    if (!rows.length) return [];
    const owners = rows.map(l => l.id);
    const stops = bounded((await this.sql.query<Stop>(
      "select id,load_id,sequence,facility_id from stops where load_id=any($1) order by sequence, id collate \"C\" limit 101",
      [owners])).rows);
    const child = async (table: string) => bounded((await this.sql.query<{id:string; load_id:string; name:string}>(
      `select id,load_id,name from ${table} where load_id=any($1) order by id collate "C" limit 101`, [owners])).rows);
    const shipments = await child("shipments");
    const events = await child("tracking_events");
    const notes = await child("dispatch_notes");
    const facilities = await this.names("facilities", stops.map(s => s.facility_id));
    const preferences = await this.names("preferences", rows.map(l => l.customer_key));
    const profiles = await this.names("profiles", rows.map(l => l.carrier_key));
    const visits = group(stops, s => ({ Id: s.id, Sequence: s.sequence, FacilityName: facilities.get(s.facility_id) ?? null }));
    const item = (r: { id: string; name: string }): Item => ({ Id: r.id, Name: r.name ?? null as any });
    const ships = group(shipments, item), evs = group(events, item), nts = group(notes, item);
    return rows.map(l => this.project({
      Id: l.id, Reference: l.reference ?? null as any, CarrierName: l.carrier ?? null,
      CustomerName: l.customer ?? null, EquipmentType: l.equipment_type ?? null,
      Preferences: l.customer_key === null ? null : preferences.get(l.customer_key) ?? null,
      Profile: l.carrier_key === null ? null : profiles.get(l.carrier_key) ?? null,
    }, { Stops: visits(l.id), Shipments: ships(l.id), Events: evs(l.id), Notes: nts(l.id) }));
  }

  async write(scope: string, ids: string[], docs: Doc[]) {
    await this.sql.query("delete from documents where scope=$1 and root=any($2)", [scope, ids]);
    if (!docs.length) return;
    await this.sql.query("INSERT INTO documents (scope, root, body) select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc",
      [scope, JSON.stringify(docs)]);
  }

  async replace(scope: string, ids: string[]) {
    await this.write(scope, ids, await this.build(ids));
  }
}

export function search(store: Store) {
  return {
    async backfill() {
      const { id, last_root } = await store.start();
      let cursor = last_root;
      while (true) {
        const ids = await store.scan(cursor);
        if (!ids.length) break;
        await store.checkpoint(id, ids);
        cursor = ids.at(-1)!;
      }
      await store.publish(id);
    },
    apply(change: Change) {
      return store.transaction(async () => {
        const scope = await store.published();
        for await (const ids of store.owners(change)) await store.replace(scope, ids);
      });
    }
  };
}
