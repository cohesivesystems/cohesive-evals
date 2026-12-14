import { parseBody } from "./input.js";
import { registerCatalog } from "./catalog.js";
import { registerFulfillment } from "./fulfillment.js";
import { seed } from "./seed.js";
import Fastify from "fastify";
import pg from "pg";
import { z } from "zod";
import { ship, type Order } from "./order.js";

const db = new pg.Pool();
const app = Fastify({ routerOptions: { maxParamLength: 2048 } });
if (process.argv[2] === "--seed") {
  await seed(db, process.argv[3]);
  await db.end();
  process.exit(0);
}

app.removeContentTypeParser("application/json");
app.addContentTypeParser("application/json", { parseAs: "string" }, (req, text, done) => {
  // These transitions take no input, even when a client sends a body.
  if (req.routeOptions.url === "/orders/:id/:action" &&
      ["cancel", "submit", "pack", "unpack", "hold", "release"].includes((req.params as { action: string }).action))
    return done(null, undefined);
  let body: unknown;
  try {
    body = parseBody(text.toString());
  } catch {
    return done(Object.assign(new Error("Invalid JSON"), { statusCode: 400 }));
  }
  done(null, body);
});
app.addHook("onRequest", async req => {
  if (req.headers["content-length"] === "0") delete req.headers["content-type"];
});
app.setNotFoundHandler((_, reply) => reply.code(404).send());
registerCatalog(app, db);
registerFulfillment(app, db);

function change(order: Order, action: string, body: unknown): Order | number {
  if (action === "shipping") return order;
  if (action === "submit")
    return order.status === "Draft" ? { ...order, status: "Submitted" } : 409;
  if (action === "cancel")
    return ["Draft", "Cancelled"].includes(order.status) ? { ...order, status: "Cancelled" } : 409;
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

function conflict(action: string, status: string) {
  switch (action) {
    case "submit": return status === "Cancelled" ? "OrderCancelled" : "OrderNotDraft";
    case "cancel": return "OrderNotCancellable";
    case "pack": return "OrderNotPackable";
    case "unpack": return "OrderNotUnpackable";
    case "ship": return "NotShippable";
    default: return "NotPacked";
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
        return reply.code(next).send(next === 409 ? { code: conflict(action, result.rows[0].status) } : undefined);
      }
      if (action !== "shipping") await connection.query(
        "UPDATE orders SET status=$2, shipping_hold=$3, remaining=$4 WHERE id=$1",
        [id, next.status, next.held, next.remaining]);
      await connection.query("COMMIT");
      if (["pack", "unpack", "submit", "cancel"].includes(action)) return { id, status: next.status };
      return next;
    } catch (error) {
      await connection.query("ROLLBACK");
      throw error;
    } finally {
      connection.release();
    }
  }
});

await app.listen({ host: "127.0.0.1", port: Number(process.env.PORT ?? 5088) });
