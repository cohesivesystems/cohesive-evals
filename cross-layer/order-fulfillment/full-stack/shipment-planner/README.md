# Plan a shipment with live dispatch actions

The product planner can inspect one order, propose a dispatch quantity, and refer the balance to a supervisor. A real MCP server supplies the current offer. The application checks the proposed split and re-reads authorization before returning it. The coding-agent semantic MCP is a separate experimental condition. [Task](task.md) · [Issue #134](https://github.com/cohesivesystems/cohesive-evals/issues/134)

All three fresh submissions returned 404 for the first registered planning check. An initial run had only the product MCP SDK. After admitting the official inference SDK in all arms and the published runtime bundle in native arms, all three matched sessions again exhausted the token budget before implementing the endpoint. Both sets of submissions are frozen. They made no inference requests in the initial run.

The development references use the same OpenAI .NET and MCP .NET clients. Conventional calls the provider directly. Cohesive declares the tool-selection and proposal inputs and results as two Requests. Each binds to one provider SDK invocation. The provider client has retries disabled. The application may start a second proposal when the observed order changes. [Provider SDK #630](https://github.com/cohesivesystems/cohesive/pull/630)

The deterministic gateway records the real model-client requests. An independent stdio forwarder records calls to the product MCP server. The verifier checks exact plans, eight seeded quantity cases, five provider faults, a hold while a proposal is in flight, unchanged order tuple versions and restart. The bounded native model exercises 8 states, 56 edges and 64 deterministic 32-step schedules; deliberately trusting a stale proposal violates the claim.

## Real inference

Live results are separate from deterministic qualification. Each recorded case uses a pinned local Ollama image and model manifest, an isolated restored database, and the same product code paths as the scripted gateway. The small Qwen3 model repeatedly added request quantities to a tool that accepts only orderId. The product rejected these calls before dispatch. The Qwen2.5 model also produced invalid plans, including replies with prose or incorrect quantities. An HTTP 503 is a safe outcome and an unsuccessful user task. These individual cases do not estimate a model success rate or a stack effect. The raw model and tool transcripts are retained in the evidence folders.
