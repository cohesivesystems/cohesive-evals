import assert from "node:assert/strict";
import { setTimeout as sleep } from "node:timers/promises";
import Fastify from "fastify";

// Lives outside the killed producer. Acknowledgements can be withheld even
// after a business effect has been recorded.
export async function checkDelivery(phase, winner) {
  const receiver = Fastify();
  const effects = new Map();
  const attempts = [];
  const errors = [];
  let carrierStart;
  let carrierRetry;
  let billingReady;
  let restart;
  let stall = true;
  let outage = true;
  receiver.post("/:name", (request, reply) => {
    const { name } = request.params;
    const { id, key, quantity } = request.body;
    if (name === "analytics") {
      if (request.body.unit !== (id === "e" ? "each" : null)) errors.push("Wrong unit");
    } else if ("unit" in request.body) errors.push("Changed legacy payload");
    const identity = [name, id, key].join("/");
    attempts.push(identity);
    if (!restart && name === "carrier") {
      carrierStart ??= Date.now();
      if (identity === "carrier/b/one" && !effects.has(identity))
        console.log("Milliseconds to finish B from first carrier request", Date.now() - carrierStart);
    }
    if (restart && identity === "carrier/a/one") carrierRetry ??= Date.now() - restart;
    if (restart && identity === "billing/a/two") billingReady ??= Date.now() - restart;
    if (identity === "carrier/b/two" && outage) {
      outage = false;
      return reply.code(503).send();
    }
    if (name === "carrier" && id === "a" && key === "two" && stall)
      errors.push("Overtook unacknowledged shipment");
    if (effects.has(identity) && effects.get(identity) !== quantity)
      errors.push("Changed replay payload");
    effects.set(identity, quantity);
    if (identity === "carrier/a/one" && stall) return reply.hijack();
    return reply.code(204).send();
  });
  const base = await receiver.listen({ host: "127.0.0.1", port: 0 });
  async function until(predicate) {
    const end = Date.now() + 95000;
    while (!predicate()) {
      assert.ok(Date.now() < end, "Timed out: " + JSON.stringify(attempts.slice(-25)));
      await sleep(50);
    }
  }
  try {
    await phase(["carrier"], base, async call => {
      await call("a", "shipping");
      await until(() => effects.has("carrier/a/one") && effects.has("carrier/b/one"));
      assert.ok(attempts.filter(x => x === "carrier/b/two").length >= 2);
      assert.deepEqual(errors, []);
      // Kill the producer while the receiver has accepted a/one without replying.
    });
    restart = Date.now();
    await phase(["carrier", "billing"], base, async call => {
      await call("a", "shipping");
      await until(() => carrierRetry !== undefined && billingReady !== undefined);
      console.log("Milliseconds from restart", { carrierRetry, billingReady });
      assert.deepEqual(errors, []);
      stall = false;
      await until(() => effects.has("carrier/a/two"));
      // An accepted v1 command is still replayable after the v2 event shape ships.
      assert.deepEqual(await call("a", "ship", { key: "one", quantity: 1 }),
        { id: "a", key: "one", quantity: 1 });
      assert.deepEqual(await call("a", "ship", { key: "one", quantity: 2 }), { code: "KeyReused" });
      await call("e", "pack", {});
      const input = { key: "live", quantity: 2 };
      for (let i = 0; i < 2; i++)
        assert.deepEqual(await call("e", "ship", input), { id: "e", ...input });
      assert.deepEqual(await call("e", "ship", { key: "denied", quantity: 2 }), { code: "NotShippable" });
      await until(() => effects.size >= 14);
    }, restart);
    await phase(["carrier", "billing", "analytics"], base, async call => {
      await call("e", "shipping");
      await until(() => effects.size >= 21);
      const last = { key: "last", quantity: 1 };
      assert.deepEqual(await call("e", "ship", last), { id: "e", ...last });
      await until(() => ["carrier", "billing", "analytics"].every(name => effects.has(name + "/e/last")));
      for (const name of ["carrier", "billing", "analytics"]) {
        const rows = [...effects].filter(([key]) => key.startsWith(name + "/"));
        const order = id => rows.filter(([key]) => key.startsWith(name + "/" + id + "/"))
          .map(([key, quantity]) => [key.split("/")[2], quantity]);
        assert.equal(rows.length, 8);
        assert.deepEqual(order("a"), [["one", 1], ["two", 2]]);
        assert.deepEqual(order("b"), [["two", 2], ["one", 1]]);
        assert.deepEqual(order("d"), [["one", 1]]);
        assert.deepEqual(order("e"), [["live", 2], ["last", 1]]);
        assert.deepEqual(order("c"), [[winner, 2]]);
      }
      assert.deepEqual(errors, []);
    });
  } finally {
    receiver.server.closeAllConnections();
    await receiver.close();
  }
}
