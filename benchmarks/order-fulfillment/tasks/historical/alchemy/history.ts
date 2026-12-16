import type { FastifyInstance } from "fastify";
import type pg from "pg";

export async function installHistory(db: pg.Pool) {
  await db.query(`
    CREATE TABLE IF NOT EXISTS import_progress (
      batch_id text PRIMARY KEY, state text NOT NULL, rate integer NOT NULL CHECK (rate BETWEEN 1 AND 128),
      imported integer NOT NULL DEFAULT 0, total integer NOT NULL, last_ordinal integer,
      due timestamptz NOT NULL DEFAULT now()
    )`);
}

// The control endpoints and the worker serialize on the same progress row.
// The two ticket writes and the cursor advance share one PostgreSQL statement.
const step = `
  WITH job AS (
    SELECT * FROM import_progress WHERE state='Running' AND due <= now()
    ORDER BY due, batch_id LIMIT 1 FOR UPDATE SKIP LOCKED
  ), ticket AS (
    SELECT h.* FROM job j JOIN picking_history h USING (batch_id)
    WHERE j.last_ordinal IS NULL OR h.ordinal > j.last_ordinal
    ORDER BY h.ordinal LIMIT 1
  ), assignment AS (
    INSERT INTO picking_assignment(order_id,location,priority)
    SELECT order_id,location,priority FROM ticket
  ), line AS (
    INSERT INTO picking_line(id,order_id,sku,quantity)
    SELECT order_id,order_id,sku,quantity FROM ticket
  )
  UPDATE import_progress p SET imported=p.imported+1, last_ordinal=t.ordinal,
    state=CASE WHEN p.imported+1=p.total THEN 'Completed' ELSE 'Running' END,
    due=clock_timestamp() + interval '1 second'/p.rate
  FROM ticket t WHERE p.batch_id=t.batch_id RETURNING p.rate`;

const fields = 'batch_id AS "batchId", state, imported, total, rate AS "rowsPerSecond"';
type Batch = { Params: { batch: string } };

export async function registerHistory(app: FastifyInstance, db: pg.Pool) {
  // Order-only fixtures have no warehouse archive to import.
  if (!(await db.query("SELECT to_regclass('picking_history') AS archive")).rows[0].archive) return;
  const path = "/picking-imports/:batch";
  app.get<Batch>(path, async (req, reply) => {
    const result = await db.query(`SELECT ${fields} FROM import_progress WHERE batch_id=$1`, [req.params.batch]);
    return result.rows[0] ?? reply.code(404).send();
  });
  app.put<Batch>(path, async (req, reply) => {
    const rate = (req.body as { rowsPerSecond?: unknown } | null)?.rowsPerSecond;
    if (typeof rate !== "number" || !Number.isInteger(rate) || rate < 1 || rate > 128)
      return reply.code(400).send();
    const result = await db.query(`
      INSERT INTO import_progress(batch_id,state,total,rate)
      SELECT $1,'Running',count(*),$2 FROM picking_history WHERE batch_id=$1 HAVING count(*)>0
      ON CONFLICT(batch_id) DO UPDATE SET rate=excluded.rate RETURNING ${fields}`, [req.params.batch, rate]);
    return result.rows[0] ?? reply.code(404).send();
  });
  for (const [action, state] of [["pause", "Paused"], ["resume", "Running"]]) {
    app.post<Batch>(path + "/" + action, async (req, reply) => {
      const result = await db.query(`
        UPDATE import_progress SET state=CASE WHEN state='Completed' THEN state ELSE $2 END
        WHERE batch_id=$1 RETURNING ${fields}`, [req.params.batch, state]);
      return result.rows[0] ?? reply.code(404).send();
    });
  }

  async function tick() {
    try {
      const { rows } = await db.query(step);
      setTimeout(tick, rows.length ? Math.ceil(1000 / rows[0].rate) : 10);
    } catch (error) {
      console.warn("Import will retry from committed progress", error);
      setTimeout(tick, 200);
    }
  }
  void tick();
}
