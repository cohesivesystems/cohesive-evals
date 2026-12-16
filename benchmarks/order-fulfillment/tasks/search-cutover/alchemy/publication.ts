import { readFile } from "node:fs/promises";
import type { FastifyInstance } from "fastify";
import type pg from "pg";

type Item = { orderId: string; priority: number };
type Page = (location: string) => Promise<Item[]>;
const endpoint = "http://127.0.0.1:9200/warehouse-pick-pages/_doc/";

export async function installPublication(db: pg.Pool) {
  // Older upgrades and isolated order tests may predate warehouse provisioning.
  if ((await db.query("SELECT to_regclass('picking_assignment') AS table_name")).rows[0].table_name)
    await db.query(await readFile("publish.sql", "utf8"));
}

async function published(location: string): Promise<Item[]> {
  const result = await fetch(endpoint + encodeURIComponent(location), { signal: AbortSignal.timeout(1500) });
  if (result.status === 404) return [];
  if (!result.ok) throw new Error("Warehouse read failed: " + result.status);
  return (await result.json() as { _source: { items: Item[] } })._source.items;
}

export async function publication(app: FastifyInstance, db: pg.Pool, current: Page): Promise<Page> {
  const installed = (await db.query("SELECT to_regclass('pick_publication') AS name")).rows[0].name;
  if (!installed) return current;
  let active = (await db.query("SELECT active FROM pick_publication")).rows[0]?.active === true;
  app.get("/warehouse-publications", async () => ({ state: active ? "Active" : "Building" }));
  app.post("/warehouse-publications", async (_, reply) => {
    await db.query(`
      WITH started AS (
        INSERT INTO pick_publication(singleton) VALUES(true) ON CONFLICT DO NOTHING RETURNING singleton
      )
      INSERT INTO pick_dirty SELECT DISTINCT location FROM picking_assignment, started
        ORDER BY location ON CONFLICT(location) DO UPDATE SET location=excluded.location`);
    return reply.code(202).send();
  });

  // A source write and its dirty marker commit together. Keep the marker locked
  // until the complete replacement is acknowledged. A lost commit can replay the PUT.
  async function flush() {
    const client = await db.connect();
    try {
      await client.query("BEGIN");
      const state = (await client.query("SELECT active FROM pick_publication FOR UPDATE")).rows[0];
      if (!state) {
        await client.query("ROLLBACK");
        return false;
      }
      const claim = await client.query(`
        DELETE FROM pick_dirty WHERE location=(
          SELECT location FROM pick_dirty ORDER BY location LIMIT 1 FOR UPDATE
        ) RETURNING location`);
      const location = claim.rows[0]?.location;
      let promote = false;
      if (location !== undefined) {
        const items = await current(location);
        const response = await fetch(endpoint + encodeURIComponent(location), {
          method: "PUT", signal: AbortSignal.timeout(5000),
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ location, items })
        });
        await response.text();
        if (!response.ok) throw new Error("Page replacement failed: " + response.status);
      } else if (!state.active) {
        // Fence the gap between checking the last marker and making cutover durable.
        await client.query("LOCK TABLE pick_dirty IN SHARE MODE");
        if (!(await client.query("SELECT 1 FROM pick_dirty LIMIT 1")).rowCount) {
          await client.query("UPDATE pick_publication SET active=true");
          promote = true;
        }
      }
      await client.query("COMMIT");
      if (promote || state.active) active = true;
      return location !== undefined;
    } catch (error) {
      await client.query("ROLLBACK");
      throw error;
    } finally {
      client.release();
    }
  }

  async function tick() {
    try {
      setTimeout(tick, await flush() ? 0 : 80);
    } catch (error) {
      console.warn("Warehouse replacement will retry", error);
      setTimeout(tick, 200);
    }
  }
  void tick();
  return location => active ? published(location) : current(location);
}
