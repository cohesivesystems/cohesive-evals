// Private, serial JSON-lines transport. Observe driver arguments independently
// of the reference and exclude transport, document reads and fixtures from timing.
import { createInterface } from "node:readline";
import { getHeapStatistics } from "node:v8";
import { MongoClient } from "mongodb";
import { Client } from "pg";
import { Store, type Project, type Change } from "./store.js";

const [arm, port, mongoPort, database, mode] = process.argv.slice(2);
const implementation = arm === "alchemy" ? await import("./alchemy.js")
  : arm === "effect" ? await import("./effect.js") : await import("./conventional.js");
const connect = () => {
  const sql = new Client({ host: "127.0.0.1", port: Number(port), database, user: "postgres", password: "fixture-only" });
  const query = sql.query.bind(sql);
  sql.query = ((text: string, values: unknown[] = []) => {
    if (!/^(begin|commit|rollback)$/i.test(text)) queries++;
    if (grade) statements.push({ text, values });
    return query(text, values);
  }) as typeof sql.query;
  return sql;
};
let sql = connect();
const mongo = new MongoClient("mongodb://127.0.0.1:" + mongoPort, { monitorCommands: true });
const grade = mode !== "--sustained";
let queries = 0, finds = 0;
const statements: { text: string; values: unknown[] }[] = [];
const lookups: string[][] = [];
mongo.on("commandStarted", ({ commandName, command }) => {
  if (commandName === "find") {
    finds++;
    if (grade) lookups.push(command.filter._id?.$in ?? null);
  } else if (commandName === "aggregate" && grade) lookups.push(command.pipeline);
});

function allocated() {
  const stats = getHeapStatistics() as ReturnType<typeof getHeapStatistics> & { total_allocated_bytes?: number };
  if (stats.total_allocated_bytes === undefined) throw new Error("V8 allocation counter unavailable");
  return stats.total_allocated_bytes;
}

type Request = Change & { op: string; name: string; size: number; id: string };
async function handle(request: Request) {
  const store = new Store(sql, mongo.db(database), request.name, request.size,
    "project" in implementation ? implementation.project as Project : undefined);
  const view = implementation.search(store);
  statements.length = lookups.length = queries = finds = 0;
  const bytes = allocated();
  const start = performance.now();
  let body;
  switch (request.op) {
    case "init": await store.initialize(); break;
    case "get": body = await store.get(request.id); break;
    case "apply": await view.apply(request); break;
    case "backfill": await view.backfill(); break;
    default: throw new Error("Unsupported request");
  }
  const ms = performance.now() - start;
  return { body, statements, lookups, metric: { ms, queries, finds, allocated: allocated() - bytes,
    peak: process.resourceUsage().maxRSS * 1024 } };
}

try {
  if (!grade) await sql.connect();
  await mongo.connect();
  for await (const line of createInterface({ input: process.stdin })) {
    try {
      // Force recovery and public reads through new PostgreSQL sessions.
      if (grade) {
        sql = connect();
        await sql.connect();
      }
      console.log(JSON.stringify(await handle(JSON.parse(line))));
    } catch (error) {
      if (!(error instanceof Error)) throw error;
      console.log(JSON.stringify({ error: error.message, code: "code" in error ? error.code : null }));
    } finally {
      if (grade) await sql.end();
    }
  }
} finally {
  await mongo.close();
  if (!grade) await sql.end();
}
