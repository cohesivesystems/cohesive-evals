import type { FastifyInstance } from "fastify";
import type pg from "pg";

export function quantities(app: FastifyInstance, db: pg.Pool) {
  map("/v2/picking-lines/:id", "picking_line", "quantity", "id=$1", 1);
  map("/v2/picking-stock/:id/:sku", "picking_stock", "units", "location=$1 AND sku=$2", 0);

  function map(route: string, table: string, column: string, key: string, minimum: number) {
    app.route<{ Params: { id: string; sku?: string }; Body: { milli?: number } }>({
      method: ["GET", "PUT"], url: route,
      async handler(req, reply) {
        const { id, sku } = req.params;
        const args: (string | number)[] = sku === undefined ? [id] : [id, sku];
        let sql = `SELECT coalesce(${column}_milli,${column}::bigint*1000) AS value FROM ${table} WHERE ${key}`;
        if (req.method === "PUT") {
          const milli = req.body?.milli;
          if (typeof milli !== "number" || !Number.isSafeInteger(milli) || milli < minimum || milli > 2147483647000)
            return reply.code(400).send();
          args.push(milli);
          sql = `UPDATE ${table} SET ${column}_milli=$${args.length} WHERE ${key} RETURNING ${column}_milli AS value`;
        }
        const [row] = (await db.query(sql, args)).rows;
        return row ? { milli: Number(row.value) } : reply.code(404).send();
      }
    });
  }
}
