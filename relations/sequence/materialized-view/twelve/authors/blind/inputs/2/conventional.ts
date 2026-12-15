import type { Client } from "pg";
import type { Db } from "mongodb";

type Row = { Id: string; LoadId?: string };
export type Change = { kind: string; before: Row | null; after: Row | null };
type Load = { id: string; reference: string; carrier_key: string | null; carrier: string | null;
  customer_key: string | null; customer: string | null; type: string | null };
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
  ["Profile", "select l.id from loads l join carriers c on c.id=l.carrier_id where l.carrier_id=$1 and l.id>$2 order by l.id limit $3"],
  ["Customer", "select id from loads where customer_id=$1 and id>$2 order by id limit $3"],
  ["Preferences", "select l.id from loads l join customers u on u.id=l.customer_id where l.customer_id=$1 and l.id>$2 order by l.id limit $3"],
  ["Equipment", "select id from loads where equipment_id=$1 and id>$2 order by id limit $3"],
  ["EquipmentType", "select l.id from loads l join equipment e on e.id=l.equipment_id where e.type_id=$1 and l.id>$2 order by l.id limit $3"],
]);
const childKinds = new Set(["Stop", "Shipment", "TrackingEvent", "DispatchNote"]);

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
      try { await this.sql.query("rollback"); } catch { /* keep original error */ }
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
    if (kind === "Load" || childKinds.has(kind)) {
      const ids = [...new Set([before, after].flatMap(r => r ? [kind === "Load" ? r.Id : r.LoadId!] : []))]
        .filter(id => typeof id === "string");
      for (let i = 0; i < ids.length; i += this.size) yield ids.slice(i, i + this.size);
      return;
    }
    const query = reverse.get(kind);
    if (!query) throw new Error("Unsupported change");
    const keys = [...new Set([before, after].flatMap(r => r ? [r.Id] : []))];
    const seen = new Set<string>();
    for (const key of keys) {
      let cursor = "";
      while (true) {
        const result = await this.sql.query<{id:string}>(query, [key, cursor, this.size]);
        if (!result.rows.length) break;
        const ids = result.rows.map(r => r.id);
        cursor = ids.at(-1)!;
        const fresh = keys.length > 1 ? ids.filter(id => !seen.has(id)) : ids;
        if (keys.length > 1) fresh.forEach(id => seen.add(id));
        if (fresh.length) yield fresh;
        if (ids.length < this.size) break;
      }
    }
  }

  async names(collection: string, keys: (string | null)[]) {
    const ids = [...new Set(keys.filter((key): key is string => key !== null && key !== undefined))];
    if (!ids.length) return new Map<string,string>();
    const rows = await this.db.collection<{_id:string; Name:string}>(collection)
      .find({ _id: { $in: ids } }).limit(101).toArray();
    return new Map(bounded(rows).map(r => [r._id, r.Name ?? null]));
  }

  async children(table: string, owners: string[]) {
    if (!owners.length) return [] as { id: string; load_id: string; name: string }[];
    const { rows } = await this.sql.query<{ id: string; load_id: string; name: string }>(
      `select id,load_id,name from ${table} where load_id=ANY($1) order by id collate "C" limit 101`, [owners]);
    return bounded(rows);
  }

  async replace(scope: string, ids: string[]) {
    const { rows } = await this.sql.query<Load>(`
      select l.id,l.reference,c.id as carrier_key,c.name as carrier,u.id as customer_key,u.name as customer,
        t.name as type
      from loads l
      left join carriers c on c.id=l.carrier_id
      left join customers u on u.id=l.customer_id
      left join equipment e on e.id=l.equipment_id
      left join equipment_types t on t.id=e.type_id
      where l.id=ANY($1)`, [ids]);
    const owners = rows.map(l => l.id);
    const stops = owners.length ? bounded((await this.sql.query<Stop>(
      `select id,load_id,sequence,facility_id from stops where load_id=ANY($1) order by sequence,id collate "C" limit 101`,
      [owners])).rows) : [];
    const shipments = await this.children("shipments", owners);
    const events = await this.children("tracking_events", owners);
    const notes = await this.children("dispatch_notes", owners);
    const facilities = await this.names("facilities", stops.map(s => s.facility_id));
    const prefs = await this.names("preferences", rows.map(l => l.customer_key));
    const profiles = await this.names("profiles", rows.map(l => l.carrier_key));
    const visits = group(stops, s => ({ Id: s.id, Sequence: s.sequence, FacilityName: facilities.get(s.facility_id) ?? null }));
    const item = (r: { id: string; name: string }) => ({ Id: r.id, Name: r.name });
    const ships = group(shipments, item), evs = group(events, item), nts = group(notes, item);
    const docs = rows.map(l => this.project({
      Id: l.id, Reference: l.reference, CarrierName: l.carrier ?? null, CustomerName: l.customer ?? null,
      EquipmentType: l.type ?? null,
      Preferences: l.customer_key === null ? null : prefs.get(l.customer_key) ?? null,
      Profile: l.carrier_key === null ? null : profiles.get(l.carrier_key) ?? null,
    }, { Stops: visits(l.id), Shipments: ships(l.id), Events: evs(l.id), Notes: nts(l.id) }));
    await this.sql.query("DELETE FROM documents WHERE scope=$1 AND root=ANY($2)", [scope, ids]);
    if (docs.length) await this.sql.query(
      "INSERT INTO documents (scope,root,body) SELECT $1, doc->>'Id', doc FROM jsonb_array_elements($2::jsonb) doc",
      [scope, JSON.stringify(docs)]);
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
        if (ids.length < store.size) break;
      }
      await store.publish(id);
    },
    async apply(change: Change): Promise<void> {
      if (change.kind === "Facility" && !change.before) return;
      if (change.kind === "TrackingEvent" && change.before && change.after
          && change.before.LoadId !== change.after.LoadId) {
        await this.apply({ ...change, after: null });
        return this.apply({ ...change, before: null });
      }
      return store.transaction(async () => {
        const scope = await store.published();
        for await (const ids of store.owners(change)) await store.replace(scope, ids);
      });
    }
  };
}
