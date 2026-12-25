import { startWorkers } from "./dispatch.mjs";
import pg from "pg";
const model = process.argv[3] === "raw" ? "order" : process.argv[3];
const { change, ship } = await import(`./dist/${model}.js`);
const subscribers = JSON.parse(process.env.SUBSCRIBERS);

const db = new pg.Pool({ connectionString: process.env.CLUSTER_DATABASE_URL });
if (process.argv[2] === "start") {
  await db.query(`
    CREATE TABLE orders (id text PRIMARY KEY, status text, shipping_hold boolean, remaining int);
    CREATE TABLE shipments (seq bigint GENERATED ALWAYS AS IDENTITY, id text REFERENCES orders,
      key text, quantity int, PRIMARY KEY (id, key));
  `);
}

if (process.env.EVENT_VERSION === "2") {
  await db.query(`ALTER TABLE shipments ADD COLUMN IF NOT EXISTS unit text;
    ALTER TABLE shipments ALTER COLUMN unit SET DEFAULT 'each'`);
}

if (subscribers.length) await startWorkers(db, subscribers);

export async function execute(id, action, input) {
  if (action === "pack") {
    await db.query("INSERT INTO orders VALUES ($1,'Packed',false,3)", [id]);
    return { id };
  }
  if (action === "history") {
    const result = await db.query("SELECT quantity FROM shipments WHERE id=$1 ORDER BY seq", [id]);
    return { quantities: result.rows.map(row => row.quantity) };
  }
  const connection = await db.connect();
  let committed = false;
  try {
    await connection.query("BEGIN");
    const { rows: [order] } = await connection.query(
      "SELECT id,status,shipping_hold AS held,remaining FROM orders WHERE id=$1 FOR UPDATE", [id]);
    if (action === "shipping") return order;
    const { key, quantity } = input;
    const { rows: [prior] } = await connection.query(
      "SELECT id,key,quantity FROM shipments WHERE id=$1 AND key=$2", [id, key]);
    if (prior) return prior.quantity === quantity ? prior : { code: "KeyReused" };
    const next = ship ? ship(order, quantity) : change(order, "ship", { quantity });
    if (next === 409) return { code: "NotShippable" };
    if (typeof next === "number") throw Error("Invalid probe request");
    await connection.query("UPDATE orders SET status=$2,remaining=$3 WHERE id=$1",
      [id, next.status, next.remaining]);
    await connection.query("INSERT INTO shipments(id,key,quantity) VALUES ($1,$2,$3)",
      [id, key, quantity]);
    if (subscribers.length) await connection.query(
      "INSERT INTO progress(subscriber,id) SELECT unnest($1::text[]),$2 ON CONFLICT DO NOTHING",
      [subscribers, id]);
    await connection.query("COMMIT");
    committed = true;
    return { id, key, quantity };
  } finally {
    try {
      if (!committed) await connection.query("ROLLBACK");
    } finally {
      connection.release();
    }
  }
}
