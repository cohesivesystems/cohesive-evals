import { parseBody } from "./input.js";
import { readFile } from "node:fs/promises";
import type pg from "pg";
import { z } from "zod";

const id = z.string().refine(value => value.trim().length > 0);
const fixture = z.object({
  orders: z.array(z.object({
    id, status: z.enum(["Draft", "Submitted", "Packed", "Cancelled"]), remaining: z.int32().positive().default(1)
  })),
  inventory: z.array(z.object({ sku: id, available: z.int32().nonnegative(),
    maxPerOrder: z.int32().positive().default(2147483647) })),
  reservations: z.array(z.object({ id, orderId: id, sku: id, quantity: z.int32().positive() }))
});

export async function seed(db: pg.Pool, filename: string) {
  if (process.env.FULFILLMENT_SETUP !== "1") throw Error("Setup disabled");
  const input = fixture.parse(parseBody(await readFile(filename, "utf8")));
  await db.query(`
    CREATE TABLE orders (
      id text COLLATE "C" PRIMARY KEY, status text NOT NULL,
      shipping_hold boolean NOT NULL DEFAULT false, remaining integer NOT NULL DEFAULT 1 CHECK (remaining >= 0)
    );
    CREATE TABLE inventory (
      sku text COLLATE "C" PRIMARY KEY, available integer NOT NULL CHECK (available >= 0),
      max_per_order integer NOT NULL DEFAULT 2147483647 CHECK (max_per_order > 0)
    );
    CREATE TABLE reservations (
      id text COLLATE "C" PRIMARY KEY, order_id text NOT NULL REFERENCES orders(id),
      sku text NOT NULL REFERENCES inventory(sku), quantity integer NOT NULL CHECK (quantity > 0)
    );
    CREATE TABLE operation_receipts (operation_key text PRIMARY KEY, input text NOT NULL, result jsonb NOT NULL);
  `);
  await db.query(`INSERT INTO orders(id,status,remaining)
    SELECT * FROM jsonb_to_recordset($1) AS o(id text,status text,remaining integer)`,
    [JSON.stringify(input.orders)]);
  await db.query(`INSERT INTO inventory SELECT * FROM jsonb_to_recordset($1) AS i(sku text,available integer,"maxPerOrder" integer)`,
    [JSON.stringify(input.inventory)]);
  await db.query(`INSERT INTO reservations SELECT * FROM jsonb_to_recordset($1)
    AS r(id text,"orderId" text,sku text,quantity integer)`, [JSON.stringify(input.reservations)]);
}
