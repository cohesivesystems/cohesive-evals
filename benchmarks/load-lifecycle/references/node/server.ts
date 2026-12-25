import { createInterface } from "node:readline";
import { Client } from "pg";
import { initial, handle, observe } from "./application.js";

export type Request = {
  op: string; id: string; load: string; units: number; start: number; end: number;
  vehicle: string; driver: string; enabled: boolean;
};
export type Reply = { result: string; revision?: number };
export type Entry = { load: string; revision: number; id: string; op: string; units: number };
export type Row = {
  load: string; start: number; end: number; units: number; delivered: number;
  remaining: number; status: string; revision: number; vehicle?: string; driver?: string;
};

const db = new Client();
await db.connect();
await db.query("create table if not exists snapshot(id int primary key, body jsonb)");
const saved = await db.query("select body from snapshot where id=1");
let state = saved.rows[0]?.body ?? initial();
console.log("ready");
for await (const line of createInterface({ input: process.stdin })) {
  const command: Request = JSON.parse(line);
  if (command.op === "Observe") {
    console.log(JSON.stringify(observe(state)));
    continue;
  }
  if (command.op === "Reset") state = initial();
  const reply = command.op === "Reset" ? { result: "OK" } : handle(state, command);
  await db.query("insert into snapshot values(1,$1) on conflict(id) do update set body=excluded.body", [state]);
  console.log(JSON.stringify(reply));
}
await db.end();
