import { checkDelivery } from "./receiver.mjs";
import assert from "node:assert/strict";
import { createInterface } from "node:readline";
import { fork, spawn } from "node:child_process";
import { once } from "node:events";
import test from "node:test";

async function phase(adapter, version, check, subscribers = [], receiver = "", restart = 0) {
  const options = {
    env: {
      ...process.env, SUBSCRIBERS: JSON.stringify(subscribers), RECEIVER: receiver,
      RESTART_EPOCH_MS: String(restart),
      EVENT_VERSION: subscribers.includes("billing") ? "2" : "1"
    }
  };
  const dotnet = ["cohesive", "cohesive-compact", "conventional"].includes(adapter);
  const binary = adapter === "cohesive-compact" && process.env.COMPACT_BINARY;
  const child = binary
    ? spawn(binary, [version], { ...options, stdio: ["ignore", "pipe", "inherit"] })
    : dotnet
    ? spawn("dotnet", [`${adapter}/bin/Debug/net10.0/Shipping.dll`, version],
      { ...options, stdio: ["ignore", "pipe", "inherit"] })
    : fork("./server.mjs", [version, adapter], options);
  const ready = dotnet ? createInterface({ input: child.stdout }) : child;
  try {
    const [base] = await Promise.race([
      once(ready, dotnet ? "line" : "message", { signal: AbortSignal.timeout(15000) }),
      once(child, "exit").then(() => { throw Error("Server exited before ready"); })
    ]);
    const call = async (id, action, body, drop = false) => {
      const response = await fetch(base + "/orders/" + id + "/" + action, {
        method: body ? "POST" : "GET",
        headers: { "content-type": "application/json", ...(drop && { "x-drop-response": "1" }) },
        body: JSON.stringify(body), signal: AbortSignal.timeout(15000)
      });
      const data = await response.json();
      assert.equal(response.status, data.code ? 409 : 200, JSON.stringify(data));
      return data;
    };
    await check(call);
  } finally {
    if (child.exitCode === null && !child.signalCode) {
      const exited = once(child, "exit");
      child.kill("SIGKILL");
      await exited;
    }
  }
}

for (const adapter of ["raw", "native", "cohesive", "cohesive-compact", "conventional", "conventional-typescript", "effect"]) {
  test(adapter, async () => {
    const first = { key: "one", quantity: 1 };
    const second = { key: "two", quantity: 2 };
    let winner;
    await phase(adapter, "start", async call => {
      for (const id of ["a", "b", "c", "d"]) await call(id, "pack", {});
      await assert.rejects(call("a", "ship", first, true), error =>
        ["UND_ERR_SOCKET", "ECONNRESET"].includes(error.cause?.code));
      assert.deepEqual(await call("b", "ship", second), { id: "b", ...second });
      assert.deepEqual(await call("b", "ship", first), { id: "b", ...first });
      const retries = await Promise.all([1, 2, 3].map(() => call("d", "ship", first)));
      for (const receipt of retries) assert.deepEqual(receipt, { id: "d", ...first });
      assert.equal((await call("d", "shipping")).remaining, 2);
      const race = await Promise.all(["x", "y"].map(key => call("c", "ship", { key, quantity: 2 })));
      assert.equal(race.filter(row => row.code === "NotShippable").length, 1);
      winner = race.find(row => !row.code).key;
      assert.ok(["x", "y"].includes(winner));
      assert.equal((await call("c", "shipping")).remaining, 1);
    });
    await phase(adapter, "upgrade", async call => {
      assert.equal((await call("a", "shipping")).remaining, 2);
      assert.deepEqual(await call("a", "ship", first), { id: "a", ...first });
      assert.deepEqual(await call("a", "ship", { ...first, quantity: 2 }), { code: "KeyReused" });
      assert.deepEqual(await call("a", "ship", second), { id: "a", ...second });
      assert.deepEqual(await call("a", "ship", first), { id: "a", ...first });
      for (const id of ["a", "b"]) {
        assert.deepEqual(await call(id, "shipping"), { id, status: "Shipped", held: false, remaining: 0 });
      }
      assert.deepEqual(await call("b", "history"), { quantities: [2, 1] });
      assert.deepEqual(await call("a", "history"), { quantities: [1, 2] });
      assert.deepEqual(await call("c", "history"), { quantities: [2] });
      assert.deepEqual(await call("d", "history"), { quantities: [1] });
    });
    await checkDelivery((names, receiver, check, restart) => phase(adapter, "upgrade", check, names, receiver, restart), winner);
  });
}
