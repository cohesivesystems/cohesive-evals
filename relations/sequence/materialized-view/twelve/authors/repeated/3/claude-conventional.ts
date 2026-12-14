import type { Client } from "pg";
import type { Db } from "mongodb";

type Row = { Id: string; LoadId?: string };
export type Change = { kind: string; before: Row | null; after: Row | null };
type Load = { id: string; reference: string; carrier_id: string | null; customer_id: string | null; equipment_id: string | null };
type Child = { id: string; load_id: string; name: string | null };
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
  ["EquipmentType", "select distinct l.id from equipment e join loads l on l.equipment_id=e.id where e.type_id=$1 and l.id>$2 order by l.id limit $3"],
]);
const owned = new Set(["Stop", "Shipment", "TrackingEvent", "DispatchNote"]);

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
      try { await this.sql.query("rollback"); } catch { /* original error wins */ }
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
    if (kind === "Load") {
      yield [...new Set([before, after].flatMap(r => r ? [r.Id] : []))];
    } else if (owned.has(kind)) {
      const ids = [...new Set([before, after].flatMap(r => r?.LoadId ? [r.LoadId] : []))];
      for (let i = 0; i < ids.length; i += this.size) yield ids.slice(i, i + this.size);
    } else {
      const query = reverse.get(kind);
      if (!query) throw new Error("Unsupported change");
      const keys = [...new Set([before, after].flatMap(r => r ? [r.Id] : []))];
      const seen = new Set<string>();
      for (const key of keys) {
        let cursor = "";
        while (true) {
          const result = await this.sql.query<{id:string}>(query, [key, cursor, this.size]);
          if (!result.rows.length) break;
          cursor = result.rows.at(-1)!.id;
          const fresh = keys.length > 1 ? result.rows.map(r => r.id).filter(id => !seen.has(id)) : result.rows.map(r => r.id);
          if (keys.length > 1) fresh.forEach(id => seen.add(id));
          if (fresh.length) yield fresh;
          if (result.rows.length < this.size) break;
        }
      }
    }
  }

  async names(collection: string, keys: (string | null)[]) {
    const ids = [...new Set(keys.filter((key): key is string => key !== null && key !== undefined))];
    if (!ids.length) return new Map<string, string | null>();
    const rows = await this.db.collection<{_id:string; Name:string | null}>(collection)
      .find({ _id: { $in: ids } }).limit(101).toArray();
    return new Map(bounded(rows).map(r => [r._id, r.Name ?? null] as [string, string | null]));
  }

  async lookup(query: string, keys: (string | null)[]) {
    const ids = [...new Set(keys.filter((key): key is string => key !== null && key !== undefined))];
    if (!ids.length) return new Map<string, string | null>();
    const { rows } = await this.sql.query<{id:string; name:string | null}>(query, [ids]);
    return new Map(rows.map(r => [r.id, r.name ?? null] as [string, string | null]));
  }

  async children(table: string, owners: string[]) {
    if (!owners.length) return (_id: string) => [] as Item[];
    const { rows } = await this.sql.query<Child>(
      `select id,load_id,name from ${table} where load_id=any($1) order by id collate "C" limit 101`, [owners]);
    return group(bounded(rows), r => ({ Id: r.id, Name: r.name as string }));
  }

  async replace(scope: string, ids: string[]) {
    const { rows } = await this.sql.query<Load>(
      "select id,reference,carrier_id,customer_id,equipment_id from loads where id=any($1)", [ids]);
    const owners = rows.map(l => l.id);
    const stops = owners.length ? bounded((await this.sql.query<Stop>(
      `select id,load_id,sequence,facility_id from stops where load_id=any($1) order by sequence,id collate "C" limit 101`,
      [owners])).rows) : [];
    const shipments = await this.children("shipments", owners);
    const events = await this.children("tracking_events", owners);
    const notes = await this.children("dispatch_notes", owners);
    const carriers = await this.lookup("select id,name from carriers where id=any($1)", rows.map(l => l.carrier_id));
    const customers = await this.lookup("select id,name from customers where id=any($1)", rows.map(l => l.customer_id));
    const types = await this.lookup(
      "select e.id,t.name from equipment e left join equipment_types t on t.id=e.type_id where e.id=any($1)",
      rows.map(l => l.equipment_id));
    const facilities = await this.names("facilities", stops.map(s => s.facility_id));
    const prefs = await this.names("preferences", rows.map(l => l.customer_id));
    const profiles = await this.names("profiles", rows.map(l => l.carrier_id));
    const visits = group(stops, s => ({ Id: s.id, Sequence: s.sequence, FacilityName: facilities.get(s.facility_id) ?? null }));
    const docs = rows.map(l => this.project({
      Id: l.id, Reference: l.reference,
      CarrierName: l.carrier_id === null ? null : carriers.get(l.carrier_id) ?? null,
      CustomerName: l.customer_id === null ? null : customers.get(l.customer_id) ?? null,
      EquipmentType: l.equipment_id === null ? null : types.get(l.equipment_id) ?? null,
      Preferences: l.customer_id === null ? null : prefs.get(l.customer_id) ?? null,
      Profile: l.carrier_id === null ? null : profiles.get(l.carrier_id) ?? null,
    }, { Stops: visits(l.id), Shipments: shipments(l.id), Events: events(l.id), Notes: notes(l.id) }));
    await this.sql.query("delete from documents where scope=$1 and root=any($2)", [scope, ids]);
    if (docs.length)
      await this.sql.query("INSERT INTO documents SELECT $1, doc->>'Id', doc FROM jsonb_array_elements($2::jsonb) doc",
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
