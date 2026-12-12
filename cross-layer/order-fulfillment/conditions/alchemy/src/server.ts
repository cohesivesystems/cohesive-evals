import Fastify from "fastify";
import pg from "pg";
import { z } from "zod";
import { ship, type Order } from "./order.js";

const db = new pg.Pool();
const app = Fastify();

function change(order: Order, action: string, body: unknown): Order | number {
  if (action === "shipping") return order;
  if (action === "pack" && ["Packed", "Submitted"].includes(order.status))
    return { ...order, status: "Packed" };
  if (action === "unpack" && order.status === "Submitted") return order;
  const input = z.object({ quantity: z.int32().positive() }).safeParse(body);
  if (action === "ship" && !input.success) return 400;
  if (order.status !== "Packed") return 409;
  switch (action) {
    case "unpack": return { ...order, status: "Submitted" };
    case "hold":
    case "release": return { ...order, held: action === "hold" };
    case "ship": return ship(order, input.data!.quantity);
    default: return 404;
  }
}

app.route<{ Params: { id: string, action: string } }>({
  method: ["GET", "POST"], url: "/orders/:id/:action",
  async handler(request, reply) {
    const { id, action } = request.params;
    if ((request.method === "GET") !== (action === "shipping")) return reply.code(405).send();
    const connection = await db.connect();
    try {
      await connection.query("BEGIN");
      const result = await connection.query<Order>(
        "SELECT id, status, shipping_hold AS held, remaining FROM orders WHERE id=$1 FOR UPDATE", [id]);
      const next = result.rowCount ? change(result.rows[0], action, request.body) : 404;
      if (typeof next === "number") {
        await connection.query("ROLLBACK");
        return reply.code(next).send();
      }
      if (action !== "shipping") await connection.query(
        "UPDATE orders SET status=$2, shipping_hold=$3, remaining=$4 WHERE id=$1",
        [id, next.status, next.held, next.remaining]);
      await connection.query("COMMIT");
      return next;
    } catch (error) {
      await connection.query("ROLLBACK");
      throw error;
    } finally {
      connection.release();
    }
  }
});

await app.listen({ host: "127.0.0.1", port: 5088 });
