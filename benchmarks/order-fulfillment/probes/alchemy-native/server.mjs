import Fastify from "fastify";
const { execute } = await import(process.argv[3] === "native" ? "./native.mjs" : "./raw.mjs");
const app = Fastify();
app.route({
  url: "/orders/:id/:action", method: ["GET", "POST"],
  async handler(request, reply) {
    const { id, action } = request.params;
    if (action === "history" && process.argv[2] !== "upgrade") return reply.code(404).send();
    const result = await execute(id, action, request.body);
    if (result.code) reply.code(409);
    if (request.headers["x-drop-response"] && !result.code) {
      reply.hijack();
      reply.raw.destroy();
      return;
    }
    return result;
  }
});
process.send(await app.listen({ host: "127.0.0.1", port: 0 }));
