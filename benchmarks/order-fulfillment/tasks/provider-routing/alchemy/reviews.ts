import type { FastifyInstance } from "fastify";
import type pg from "pg";

// The direct warehouse writer commits a move and queue entry with its line change.
// Serialize each pause with the corresponding consumer's in-flight batch.
export function registerReviews(app: FastifyInstance, db: pg.Pool) {
  app.get("/fulfillment-reviews", async () => (await db.query(`
    SELECT id::text AS id, line_id AS "lineId", previous_order_id AS "previousOrderId", order_id AS "orderId"
    FROM warehouse_reviews JOIN warehouse_moves USING(id) ORDER BY warehouse_moves.id`)).rows);
  app.post("/warehouse-consumers/reviews/replay", async (_, reply) => {
    await db.query("INSERT INTO review_pending SELECT id FROM warehouse_moves ORDER BY id ON CONFLICT DO NOTHING");
    return reply.code(202).send();
  });

  for (const [name, table] of [["reviews", "review_control"], ["search", "pick_publication"]]) {
    for (const action of ["pause", "resume"]) {
      app.post(`/warehouse-consumers/${name}/${action}`, async (_, reply) => {
        await db.query(`UPDATE ${table} SET paused=$1 WHERE singleton`, [action === "pause"]);
        return reply.code(200).send();
      });
    }
  }

  async function tick() {
    try {
      await db.query(`
        WITH running AS MATERIALIZED (SELECT singleton FROM review_control WHERE NOT paused FOR UPDATE),
          batch AS (SELECT id FROM review_pending, running ORDER BY id LIMIT 64),
          claimed AS (DELETE FROM review_pending USING batch WHERE review_pending.id=batch.id RETURNING review_pending.id)
        INSERT INTO warehouse_reviews SELECT id FROM claimed ON CONFLICT DO NOTHING`);
    } catch (error) {
      app.log.warn({ error }, "Review delivery deferred");
    }
  }
  const timer = setInterval(() => void tick(), 100);
  app.addHook("onClose", async () => clearInterval(timer));
}
