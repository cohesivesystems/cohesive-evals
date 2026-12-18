# Identify who changed an order

An operator investigating a cancelled order needs to see who released, shipped or cancelled units, how the request arrived and which stock adjustment belongs to the same action.

Keep the existing history response unchanged. Add authenticated reads at `GET /orders/{id}/activity` and `GET /inventory/{sku}/activity`. Return 404 for an unknown subject. For an existing one return 200 with a JSON list in commit order, for example

```json
[
  {"summary":"Released allowance 0 → 1","attribution":null},
  {"summary":"Released allowance 1 → 2","attribution":{"actor":"operator-a","source":"console","operation":"release-quantity","changeId":"opaque-action-id"}}
]
```

- Include the same order summaries as history. Preserve earlier edits with null attribution. Opening state is never an edit. Start stock activity at rollout, with summaries such as `Available 7 → 9` for changes to available units.
- For direct order commands, use the authenticated actor and source supplied by the host. Use the command's route name as the operation, including `cancel-remainder` for both sides of cancellation. Ignore client assertions about identity, origin, operation and action ID. Return 401 for missing or invalid credentials on direct commands and activity reads.
- Give each committed action a distinct, stable, opaque change ID shared across its order and stock entries. Do not disclose credentials, private fields or internal storage identifiers.
- Rejection, unchanged state and rollback add nothing. A retry of an already completed cancellation preserves its original attribution. Support restart and repeatable upgrade without rewriting prior entries.

This step covers direct order lifecycle commands. Deferred workflows and partner ingestion follow separately.
