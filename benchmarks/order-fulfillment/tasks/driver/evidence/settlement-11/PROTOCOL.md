# Does the existing payment implementation influence settlement design?

Start from [#260](../settlement-10/PROTOCOL.md) and replace only the payment authorization implementation with the [pinned source changes](starter/authorization.patch). Both authors see the same unmodified task and guide. Keep the application SDK a84bf476, CLI and MCP tools c15ad4ae, exporter, packages and locks, model, controller, restored database, search and provider state, 45 minutes and 60,000 positive input growth plus output tokens. Run CLI first. Freeze and reconstruct both before grading.

The starter uses an atomic Process for admission, a creation transition, a typed entity GET and a typed provider request. It still has a POST adapter for the JSON amount and a polling worker for success and decline. It contains no settlement implementation. Verify prior payment behavior and both inherited terminal orders before dispatch.

Compare capture, refund, status, store and delivery choices with #260. Distinguish SDK service composition from manual endpoint mapping and generic repository use from a dedicated settlement store. This is one development session per arm. A change in several starter patterns together cannot isolate the effect of any single one.

Repeat both crash schedules, pending retries, wire replays and retained payment and lifecycle checks. Run submitted tests separately. Disable only refund delivery in isolated copies and require a behavioral failure at commit-refunds after one capture and no refund traffic.
