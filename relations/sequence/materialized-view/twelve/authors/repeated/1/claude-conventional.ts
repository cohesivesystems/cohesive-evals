import type { Client } from "pg";
import type { Db } from "mongodb";

type Row = { Id: string; LoadId?: string };
export type Change = { kind: string; before: Row | null; after: Row | null };
type Load = { id: string; reference: string; carrier: string | null; customer: string | null;
  equipment_type: string | null; customer_id: string | null; carrier_id: string | null };
type Child = { id: string; load_id: string; name: string };
type Stop = { id: string; load_id: string; sequence: number; facility_id: string };
type Item = { Id: string; Name: string };
export type Header = { Id: string; Reference: string; CarrierName: string | null; CustomerName: string | null;
  EquipmentType: string | null; Preferences: string | null; Profile: string | null };
export type Collections = { Stops: readonly { Id: string; Sequence: number; FacilityName: string | null }[];
  Shipments: readonly Item[]; Events: readonly Item[]; Notes: readonly Item[] };
export type Project = (header: Header, children: Collections) => Header & Collections;

const reverse = new Map([
  ["Facility", "select distinct s.load_id as id from stops s join loads l on l.id=s.load_id where s.facility_id=$1 and s.load_id>$2 order by s.load_id"],
  ["Carrier", "select id from loads where carrier_id=$1 and id>$2 order by id"],
  ["Profile", "select id from loads where carrier_id=$1 and id>$2 order by id"],
  ["Customer", "select id from loads where customer_id=$1 and id>$2 order by id"],
  ["Preferences", "select id from loads where customer_id=$1 and id>$2 order by id"],
  ["Equipment", "select id from loads where equipment_id=$1 and id>$2 order by id"],
  ["EquipmentType", "select l.id from loads l join equipment e on e.id=l.equipment_id where e.type_id=$1 and l.id>$2 order by l.id"],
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
      try { await this.sql.query("rollback"); } catch { /* keep original error */ }
      throw error;
    }
  }

  async published(): Promise<string> {
    const { rows } = await this.sql.query("select id from builds where name=$1 and last_root is null", [this.name]);
    if (!rows.length) throw new Error("No published view");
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
    const result = await this.sql.query<{id:string}>("SELECT id FROM loads WHERE id>$1 ORDER BY id LIMIT $2", [cursor, this.size]);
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
    if (kind === "Load") {
      yield [row.Id];
    } else if (["Stop", "Shipment", "TrackingEvent", "DispatchNote"].includes(kind)) {
      const ids = [...new Set([before, after].flatMap(r => r?.LoadId ? [r.LoadId] : []))];
      for (let i = 0; i < ids.length; i += this.size) yield ids.slice(i, i + this.size);
    } else {
      const query = reverse.get(kind);
      if (!query) throw new Error("Unsupported change");
      let cursor = "";
      while (true) {
        const result = await this.sql.query<{id:string}>(query + " LIMIT $3", [row.Id, cursor, this.size]);
        if (!result.rows.length) return;
        yield result.rows.map(r => r.id);
        cursor = result.rows.at(-1)!.id;
      }
    }
  }

  async names(collection: string, keys: (string | null)[]) {
    const ids = [...new Set(keys.filter(key => key !== null))];
    if (!ids.length) return new Map<string,string>();
    const rows = await this.db.collection<{_id:string; Name:string}>(collection)
      .find({ _id: { $in: ids } }).limit(101).toArray();
    return new Map(bounded(rows).map(r => [r._id, r.Name]));
  }

  async children(table: string, owners: string[]) {
    const { rows } = await this.sql.query<Child>(
      `SELECT id,load_id,name FROM ${table} WHERE load_id=ANY($1) ORDER BY id COLLATE "C" LIMIT 101`, [owners]);
    return group(bounded(rows), c => ({ Id: c.id, Name: c.name }));
  }

  async replace(scope: string, ids: string[]) {
    const { rows } = await this.sql.query<Load>(`
      SELECT l.id,l.reference,l.customer_id,l.carrier_id,c.name AS carrier,cu.name AS customer,et.name AS equipment_type
      FROM loads l
      LEFT JOIN carriers c ON c.id=l.carrier_id
      LEFT JOIN customers cu ON cu.id=l.customer_id
      LEFT JOIN equipment e ON e.id=l.equipment_id
      LEFT JOIN equipment_types et ON et.id=e.type_id
      WHERE l.id=ANY($1)`, [ids]);
    const owners = rows.map(l => l.id);
    let visits = (_id: string): { Id: string; Sequence: number; FacilityName: string | null }[] => [];
    let shipments = (_id: string): Item[] => [];
    let events = shipments, notes = shipments;
    if (owners.length) {
      const stops = bounded((await this.sql.query<Stop>(
        'SELECT id,load_id,sequence,facility_id FROM stops WHERE load_id=ANY($1) ORDER BY sequence,id COLLATE "C" LIMIT 101',
        [owners])).rows);
      const facilities = await this.names("facilities", stops.map(s => s.facility_id));
      visits = group(stops, s => ({ Id: s.id, Sequence: s.sequence, FacilityName: facilities.get(s.facility_id) ?? null }));
      shipments = await this.children("shipments", owners);
      events = await this.children("tracking_events", owners);
      notes = await this.children("dispatch_notes", owners);
    }
    const prefs = await this.names("preferences", rows.map(l => l.customer_id));
    const profiles = await this.names("profiles", rows.map(l => l.carrier_id));
    const docs = rows.map(l => this.project({
      Id: l.id, Reference: l.reference, CarrierName: l.carrier ?? null, CustomerName: l.customer ?? null,
      EquipmentType: l.equipment_type ?? null,
      Preferences: (l.customer_id === null ? undefined : prefs.get(l.customer_id)) ?? null,
      Profile: (l.carrier_id === null ? undefined : profiles.get(l.carrier_id)) ?? null,
    }, { Stops: visits(l.id), Shipments: shipments(l.id), Events: events(l.id), Notes: notes(l.id) }));
    await this.sql.query("DELETE FROM documents WHERE scope=$1 AND root=ANY($2)", [scope, ids]);
    if (docs.length) await this.sql.query(
      "INSERT INTO documents (scope,root,body) SELECT $1::uuid, doc->>'Id', doc FROM jsonb_array_elements($2::jsonb) doc",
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
