import { randomUUID } from "node:crypto";
import type { FastifyInstance } from "fastify";
import type pg from "pg";
import { z } from "zod";

const identifier = z.string().refine(value => value.trim().length > 0);
const request = z.object({
  requestId: identifier, orderId: identifier, sku: identifier, quantity: z.int32()
});
type Request = z.infer<typeof request>;
type Operation = {
  input: string;
  receipt: { operationId: string; resultUrl: string };
  outcome?: string;
  failed?: boolean;
};

// Each mutation commits with its own receipt. A later refusal must undo the debit.
async function step(db: pg.Pool, key: string, input: Request, sql: string, args: unknown[]) {
  const connection = await db.connect();
  try {
    await connection.query("BEGIN");
    const encoded = JSON.stringify(input);
    const previous = await connection.query("SELECT input,result FROM operation_receipts WHERE operation_key=$1", [key]);
    if (previous.rowCount) {
      if (previous.rows[0].input !== encoded) throw Error("Step identity conflict");
      await connection.query("COMMIT");
      return previous.rows[0].result as boolean;
    }
    const applied = (await connection.query(sql, args)).rowCount === 1;
    await connection.query("INSERT INTO operation_receipts(operation_key,input,result) VALUES ($1,$2,$3)",
      [key, encoded, applied]);
    await connection.query("COMMIT");
    return applied;
  } catch (error) {
    await connection.query("ROLLBACK");
    throw error;
  } finally {
    connection.release();
  }
}

async function execute(db: pg.Pool, operationId: string, input: Request) {
  const { orderId, sku, quantity } = input;
  const order = await db.query("SELECT status FROM orders WHERE id=$1", [orderId]);
  if (!order.rowCount) return "OrderMissing";
  const reservation = await db.query("SELECT order_id,sku,quantity FROM reservations WHERE id=$1", [orderId]);
  if (reservation.rowCount) {
    const row = reservation.rows[0];
    return row.order_id === orderId && row.sku === sku && row.quantity === quantity &&
      order.rows[0].status === "Submitted" ? "ReservedAndSubmitted" : "ReservationConflict";
  }
  const stock = await db.query("SELECT max_per_order FROM inventory WHERE sku=$1", [sku]);
  if (!stock.rowCount) return "InventoryMissing";
  if (quantity <= 0) return "InvalidQuantity";
  if (quantity > stock.rows[0].max_per_order) return "QuantityLimitExceeded";
  const debited = await step(db, operationId + "/debit", input,
    "UPDATE inventory SET available=available-$2 WHERE sku=$1 AND available >= $2", [sku, quantity]);
  if (!debited) return "InsufficientStock";
  const submitted = await step(db, operationId + "/submit", input,
    "UPDATE orders SET status='Submitted' WHERE id=$1 AND status='Draft'", [orderId]);
  if (!submitted) {
    if (!await step(db, operationId + "/refund", input,
      "UPDATE inventory SET available=available+$2 WHERE sku=$1", [sku, quantity])) throw Error("Refund failed");
    return order.rows[0].status === "Cancelled" ? "OrderCancelled" : "OrderRejected";
  }
  await step(db, operationId + "/reserve", input,
    "INSERT INTO reservations(id,order_id,sku,quantity) VALUES ($1,$1,$2,$3)", [orderId, sku, quantity]);
  return "ReservedAndSubmitted";
}

export function registerFulfillment(app: FastifyInstance, db: pg.Pool) {
  const identities = new Map<string, Operation>();
  const operations = new Map<string, Operation>();
  let worker = Promise.resolve();
  app.post("/fulfillment", async (req, reply) => {
    const parsed = request.safeParse(req.body);
    if (!parsed.success) return reply.code(400).send({ code: "InvalidRequest" });
    const input = parsed.data;
    const encoded = JSON.stringify(input);
    const existing = identities.get(input.requestId);
    if (existing) {
      if (existing.input !== encoded) return reply.code(409).send({ code: "RequestIdentityConflict" });
      return reply.code(202).send(existing.receipt);
    }
    if (identities.size >= 1000) return reply.code(503).send();
    const operationId = randomUUID();
    const receipt = { operationId, resultUrl: "/fulfillment/results/" + operationId };
    const operation: Operation = { input: encoded, receipt };
    identities.set(input.requestId, operation);
    operations.set(operationId, operation);
    worker = worker.then(async () => {
      try {
        operation.outcome = await execute(db, operationId, input);
      } catch (error) {
        operation.failed = true;
        app.log.error(error);
      }
    });
    return reply.code(202).send(receipt);
  });

  app.get<{ Params: { id: string } }>("/fulfillment/results/:id", async (req, reply) => {
    const operation = operations.get(req.params.id);
    if (!operation) return reply.code(404).send();
    if (operation.failed) return reply.code(500).send({ code: "ExecutionFailed" });
    if (!operation.outcome) return reply.code(202).send();
    const status = operation.outcome === "ReservedAndSubmitted" ? "Submitted" : "Rejected";
    return { status, outcome: operation.outcome };
  });
}
