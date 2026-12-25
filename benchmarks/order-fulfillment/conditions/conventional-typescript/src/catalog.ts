import { z } from "zod";
import { randomUUID } from "node:crypto";
import type { FastifyInstance } from "fastify";
import type pg from "pg";

type Path = { Params: { id: string } };
type Row = { id: string; sku: string; quantity: number; availableStock: number };

// Budget against the public compact web JSON encoding, including UTF-16 surrogate pairs.
function webSize(value: unknown) {
  return JSON.stringify(value).replace(/\\"|[^\x20-\x7e]|[<>&'+`]/g, "123456").length;
}

export function registerCatalog(app: FastifyInstance, db: pg.Pool) {
  app.post("/orders", async (_, reply) => {
    const id = randomUUID();
    await db.query("INSERT INTO orders(id,status) VALUES($1,'Draft')", [id]);
    return reply.code(201).send({ id });
  });
  app.get<Path>("/orders/:id", async (req, reply) => {
    const order = await db.query("SELECT id,status FROM orders WHERE id=$1", [req.params.id]);
    return order.rows[0] ?? reply.code(404).send();
  });
  app.get<Path>("/inventory/:id", async (req, reply) => {
    const item = await db.query(`SELECT sku,available,max_per_order AS "maxPerOrder" FROM inventory WHERE sku=$1`, [req.params.id]);
    return item.rows[0] ?? reply.code(404).send();
  });
  const limit = z.object({ maxPerOrder: z.int32().positive() });
  app.put<Path>("/inventory/:id/quantity-limit", async (req, reply) => {
    const input = limit.safeParse(req.body);
    if (!input.success) return reply.code(400).send({ code: "InvalidRequest" });
    const item = await db.query(
      `UPDATE inventory SET max_per_order=$2 WHERE sku=$1
       RETURNING sku,available,max_per_order AS "maxPerOrder"`,
      [req.params.id, input.data.maxPerOrder]);
    return item.rows[0] ?? reply.code(404).send();
  });
  for (const endpoint of ["details", "availability"]) {
    app.get<Path>("/orders/:id/" + endpoint, async (req, reply) => {
      const { id } = req.params;
      const order = await db.query("SELECT status FROM orders WHERE id=$1", [id]);
      if (!order.rowCount) return reply.code(404).send();
      const { rows } = await db.query<Row>(
        `SELECT r.id,r.sku,r.quantity,i.available AS "availableStock"
         FROM reservations r JOIN inventory i USING(sku) WHERE r.order_id=$1 LIMIT 1001`, [id]);
      rows.sort((a, b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
      const view = endpoint === "details"
        ? { id, status: order.rows[0].status, reservations: rows }
        : rows.map(({ id: reservationId, ...row }) => ({ reservationId, ...row }));
      if (rows.length > 1000 || webSize(view) > 1_000_000)
        return reply.code(422).send({ code: "ReadResultTooLarge" });
      return view;
    });
  }
}
