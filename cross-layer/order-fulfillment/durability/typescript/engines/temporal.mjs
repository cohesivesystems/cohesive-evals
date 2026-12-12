import { appendFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { Client, Connection } from "@temporalio/client";
import { NativeConnection, Worker } from "@temporalio/worker";

const [, , engine, phase, marker] = process.argv;
const address = process.env.TEMPORAL_ADDRESS;
const connection = await Connection.connect({ address });
const workerConnection = await NativeConnection.connect({ address });
const client = new Client({ connection });
const taskQueue = "recovery";
const id = "one";
const worker = await Worker.create({
  connection: workerConnection, taskQueue,
  workflowsPath: fileURLToPath(new URL("./workflow.cjs", import.meta.url)),
  activities: {
    async first() {
      appendFileSync(marker, "first\n");
    },
    async second() {
      if (phase === "start") process.kill(process.pid, "SIGKILL");
      appendFileSync(marker, "second\n");
    }
  }
});

try {
  if (phase === "start") await client.workflow.start("recovery", { workflowId: id, taskQueue });
  const value = await worker.runUntil(client.workflow.getHandle(id).result());
  if (value !== "done") throw Error("Unexpected completion");
  console.log(JSON.stringify({ engine, id, value }));
} finally {
  await workerConnection.close();
  await connection.close();
}
