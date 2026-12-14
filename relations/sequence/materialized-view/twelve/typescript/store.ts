import type { Client } from "pg";
import type { Db } from "mongodb";

type Row = { Id: string; LoadId?: string };
export type Change = { kind: string; before: Row | null; after: Row | null };
type Load = { id: string; reference: string; carrier: string | null; customer: string | null;
  carrier_id: string | null; customer_id: string | null; equipment: string | null };
type Stop = { id: string; load_id: string; sequence: number; facility_id: string };
type Child = { id: string; load_id: string; name: string };
type Item = { Id: string; Name: string };
export type Header = { Id: string; Reference: string; CarrierName: string | null; CustomerName: string | null;
  EquipmentType: string | null; Preferences: string | null; Profile: string | null };
export type Collections = { Stops: readonly { Id: string; Sequence: number; FacilityName: string | null }[];
  Shipments: readonly Item[]; Events: readonly Item[]; Notes: readonly Item[] };
export type Project = (header: Header, children: Collections) => Header & Collections;

const reverse = new Map([
  ["Facility", "select distinct s.load_id as id from stops s join loads l on l.id=s.load_id where s.facility_id=$1 and s.load_id>$2 order by s.load_id"],
  ["EquipmentType", "select l.id from equipment e join loads l on l.equipment_id=e.id where e.type_id=$1 and l.id>$2 order by l.id"],
  ["Equipment", "select id from loads where equipment_id=$1 and id>$2 order by id"],
  ["Carrier", "select id from loads where carrier_id=$1 and id>$2 order by id"],
  ["Customer", "select id from loads where customer_id=$1 and id>$2 order by id"],
  ["Profile", "select l.id from loads l join carriers c on c.id=l.carrier_id where c.id=$1 and l.id>$2 order by l.id"],
  ["Preferences", "select l.id from loads l join customers c on c.id=l.customer_id where c.id=$1 and l.id>$2 order by l.id"]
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
      await this.sql.query("rollback");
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
    const row = after ?? before;
    if (!row) throw new Error("Missing change");
    if (kind === "Load") {
      yield [row.Id];
    } else if (["Stop", "Shipment", "TrackingEvent", "DispatchNote"].includes(kind)) {
      const ids = [...new Set([before, after].flatMap(r => r ? [r.LoadId!] : []))];
      for (let i = 0; i < ids.length; i += this.size) yield ids.slice(i, i + this.size);
    } else {
      const query = reverse.get(kind);
      if (!query) throw new Error("Unsupported change");
      let cursor = "";
      while (true) {
        const result = await this.sql.query<{id:string}>(query + " limit $3", [row.Id, cursor, this.size]);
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

  async replace(scope: string, ids: string[]) {
    const { rows } = await this.sql.query<Load>(`
      select l.id,l.reference,c.id as carrier_id,c.name as carrier,u.id as customer_id,
        u.name as customer,t.name as equipment from loads l
      left join carriers c on c.id=l.carrier_id left join customers u on u.id=l.customer_id
      left join equipment e on e.id=l.equipment_id left join equipment_types t on t.id=e.type_id
      where l.id=any($1)`, [ids]);
    const owners = rows.map(l => l.id);
    const children = async <T extends Stop | Child>(query: string): Promise<T[]> =>
      owners.length ? bounded((await this.sql.query<T>(query + " limit 101", [owners])).rows) : [];
    const stops = await children<Stop>("select id,load_id,sequence,facility_id from stops where load_id=any($1) order by sequence,id");
    const items = async (table: string) => group(await children<Child>(
      `select load_id,id,name from ${table} where load_id=any($1) order by id`), r => ({ Id: r.id, Name: r.name }));
    const shipments = await items("shipments");
    const events = await items("tracking_events");
    const notes = await items("dispatch_notes");
    const facilities = await this.names("facilities", stops.map(s => s.facility_id));
    const preferences = await this.names("preferences", rows.map(l => l.customer_id));
    const profiles = await this.names("profiles", rows.map(l => l.carrier_id));
    const visits = group(stops, s => ({ Id: s.id, Sequence: s.sequence, FacilityName: facilities.get(s.facility_id) ?? null }));
    const docs = rows.map(l => this.project({
      Id: l.id, Reference: l.reference, CarrierName: l.carrier, CustomerName: l.customer,
      EquipmentType: l.equipment, Preferences: l.customer_id === null ? null : preferences.get(l.customer_id) ?? null,
      Profile: l.carrier_id === null ? null : profiles.get(l.carrier_id) ?? null
    }, { Stops: visits(l.id), Shipments: shipments(l.id), Events: events(l.id), Notes: notes(l.id) }));
    await this.sql.query("delete from documents where scope=$1 and root=any($2)", [scope, ids]);
    await this.sql.query("insert into documents select $1, doc->>'Id', doc from jsonb_array_elements($2::jsonb) doc",
      [scope, JSON.stringify(docs)]);
  }
}
