import type { Client } from "pg";
import type { Db } from "mongodb";
import { Context, Effect } from "effect";

type Row = { Id: string; LoadId?: string };
export type Change = { kind: string; before: Row | null; after: Row | null };
type Load = {
  id: string;
  reference: string;
  carrier_id: string | null;
  carrier: string | null;
  customer_id: string | null;
  customer: string | null;
  equipment_type: string | null;
};
type Stop = { id: string; load_id: string; sequence: number; facility_id: string | null };
type Item = { Id: string; Name: string };
type NamedChild = { id: string; load_id: string; name: string };
export type Header = { Id: string; Reference: string; CarrierName: string | null; CustomerName: string | null;
  EquipmentType: string | null; Preferences: string | null; Profile: string | null };
export type Collections = { Stops: readonly { Id: string; Sequence: number; FacilityName: string | null }[];
  Shipments: readonly Item[]; Events: readonly Item[]; Notes: readonly Item[] };
export type Project = (header: Header, children: Collections) => Header & Collections;

const childKinds = new Set(["Stop", "Shipment", "TrackingEvent", "DispatchNote"]);

const reverse = new Map([
  ["Facility", `select distinct s.load_id as id from stops s join loads l on l.id=s.load_id
    where s.facility_id=$1 and s.load_id>$2 order by s.load_id limit $3`],
  ["Carrier", "select id from loads where carrier_id=$1 and id>$2 order by id limit $3"],
  ["Customer", "select id from loads where customer_id=$1 and id>$2 order by id limit $3"],
  ["Equipment", "select id from loads where equipment_id=$1 and id>$2 order by id limit $3"],
  ["EquipmentType", `select l.id from equipment e join loads l on l.equipment_id=e.id
    where e.type_id=$1 and l.id>$2 order by l.id limit $3`],
  ["Profile", `select l.id from carriers c join loads l on l.carrier_id=c.id
    where c.id=$1 and l.id>$2 order by l.id limit $3`],
  ["Preferences", `select l.id from customers c join loads l on l.customer_id=c.id
    where c.id=$1 and l.id>$2 order by l.id limit $3`],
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
      create table if not exists public.builds(
        id uuid primary key default gen_random_uuid(), name text not null, last_root text);
      create unique index if not exists build_state on public.builds(name,(last_root is null));
      create table if not exists public.documents(
        scope uuid references public.builds(id) on delete cascade, root text, body jsonb not null,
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
        // Preserve the original failure if the connection also fails during rollback.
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
    const { rows } = await this.sql.query<{
      body: (Header & Collections) | null;
    }>(`
      select d.body from builds b
      left join documents d on d.scope=b.id and d.root=$2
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
    const children = childKinds.has(kind);
    if (kind === "Load" || children) {
      const ids = [...new Set(images.map(row => {
        const id = children ? row.LoadId : row.Id;
        if (!id) throw new Error("Missing affected Load ID");
        return id;
      }))];
      for (let i = 0; i < ids.length; i += this.size) yield ids.slice(i, i + this.size);
      return;
    }

    const query = reverse.get(kind);
    if (!query) throw new Error("Unsupported change");
    const keys = [...new Set(images.map(row => row.Id))];
    // A Stop can link the same Load to both Facility IDs in a change.
    const seen = kind === "Facility" && keys.length > 1 ? new Set<string>() : undefined;
    for (const key of keys) {
      let cursor = "";
      while (true) {
        const result = await this.sql.query<{id:string}>(query, [key, cursor, this.size]);
        if (!result.rows.length) break;
        const ids = result.rows.map(row => row.id).filter(id => !seen?.has(id));
        for (const id of ids) seen?.add(id);
        if (ids.length) yield ids;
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

  async namedChildren(table: "shipments" | "tracking_events" | "dispatch_notes", owners: string[]) {
    const rows = owners.length ? bounded((await this.sql.query<NamedChild>(`
      select id,load_id,name from ${table} where load_id=any($1)
      order by id collate "C" limit 101`, [owners])).rows) : [];
    return group(rows, row => ({ Id: row.id, Name: row.name }));
  }

  async replace(scope: string, ids: string[]) {
    const { rows } = await this.sql.query<Load>(`
      select l.id,l.reference,c.id as carrier_id,c.name as carrier,
        u.id as customer_id,u.name as customer,t.name as equipment_type
      from loads l
      left join carriers c on c.id=l.carrier_id
      left join customers u on u.id=l.customer_id
      left join equipment e on e.id=l.equipment_id
      left join equipment_types t on t.id=e.type_id
      where l.id=any($1)`, [ids]);
    const owners = rows.map(l => l.id);
    const stops = owners.length ? bounded((await this.sql.query<Stop>(
      'select id,load_id,sequence,facility_id from stops where load_id=any($1) order by sequence,id collate "C" limit 101',
      [owners])).rows) : [];
    const shipments = await this.namedChildren("shipments", owners);
    const events = await this.namedChildren("tracking_events", owners);
    const notes = await this.namedChildren("dispatch_notes", owners);
    const facilities = await this.names("facilities", stops.map(stop => stop.facility_id));
    const preferences = await this.names("preferences", rows.map(load => load.customer_id));
    const profiles = await this.names("profiles", rows.map(load => load.carrier_id));
    const visits = group(stops, stop => ({
      Id: stop.id,
      Sequence: stop.sequence,
      FacilityName: stop.facility_id === null ? null : facilities.has(stop.facility_id) ? stop.facility_id : null,
    }));
    const docs = rows.map(l => this.project({
      Id: l.id,
      Reference: l.reference,
      CarrierName: l.carrier,
      CustomerName: l.customer,
      EquipmentType: l.equipment_type,
      Preferences: l.customer_id === null ? null : preferences.get(l.customer_id) ?? null,
      Profile: l.carrier_id === null ? null : profiles.get(l.carrier_id) ?? null,
    }, {
      Stops: visits(l.id),
      Shipments: shipments(l.id),
      Events: events(l.id),
      Notes: notes(l.id),
    }));
    await this.sql.query("delete from documents where scope=$1 and root=any($2)", [scope, ids]);
    if (docs.length) {
      await this.sql.query(`INSERT INTO documents (scope, root, body)
        select $1, ($3::text[])[entry.ordinality::integer], entry.doc
        from jsonb_array_elements($2::jsonb) with ordinality as entry(doc, ordinality)`,
        [scope, JSON.stringify(docs), owners]);
    }
  }
}

class Database extends Context.Service<Database, Store>()("LoadSearch/Database") {}

// Preserve database errors so failed deliveries can be retried.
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
