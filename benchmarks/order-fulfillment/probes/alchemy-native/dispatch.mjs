import { setTimeout as sleep } from "node:timers/promises";
import { deliver } from "./delivery.mjs";

// The immutable shipment ledger already commits with the order. Lock a
// subscriber's cursor, never a shipment or an order, during bounded delivery.
export async function startWorkers(db, subscribers) {
  await db.query(`CREATE TABLE IF NOT EXISTS progress (
    subscriber text, id text, through bigint DEFAULT 0,
    retry_at timestamptz DEFAULT now(), PRIMARY KEY (subscriber,id)
  )`);
  for (const subscriber of subscribers) {
    await db.query(`INSERT INTO progress(subscriber,id)
      SELECT $1,id FROM orders ON CONFLICT DO NOTHING`, [subscriber]);
    for (let i = 0; i < 2; i++) worker(db, subscriber);
  }
}

async function worker(db, subscriber) {
  while (true) {
    const client = await db.connect();
    let idle = false;
    try {
      await client.query("BEGIN");
      const { rows: [row] } = await client.query(`
        SELECT p.id, s.seq, s.key, s.quantity, s.unit FROM progress p
        CROSS JOIN LATERAL (
          SELECT seq,key,quantity,to_jsonb(shipments)->>'unit' AS unit FROM shipments
          WHERE id=p.id AND seq>p.through ORDER BY seq LIMIT 1
        ) s
        WHERE subscriber=$1 AND retry_at<=now()
        ORDER BY retry_at, s.seq LIMIT 1 FOR UPDATE OF p SKIP LOCKED`, [subscriber]);
      idle = !row;
      if (row) {
        let sent = false;
        try {
          await deliver(subscriber, row.id, row.key, row.quantity, row.unit);
          sent = true;
        } catch {
          // A lost acknowledgement can mean the receiver already applied it.
        }
        await client.query(`UPDATE progress SET through=coalesce($3,through),
          retry_at=clock_timestamp() + $4::interval WHERE subscriber=$1 AND id=$2`,
          [subscriber, row.id, sent ? row.seq : null, sent ? "0 seconds" : "250 milliseconds"]);
      }
      await client.query("COMMIT");
    } catch (error) {
      await client.query("ROLLBACK");
      throw error;
    } finally {
      client.release();
    }
    if (idle) await sleep(50);
  }
}
