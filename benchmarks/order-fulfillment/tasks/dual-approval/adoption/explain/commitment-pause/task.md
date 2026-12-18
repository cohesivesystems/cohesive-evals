# Pause new purchases from the inventory partner

During a contract dispute, a warehouse must be able to stop taking on new obligations to acquire partner stock. The warehouse must still honor everything it accepted before the pause, even requests the partner has yet to receive.

Add `POST /partner-commitments/pause` and `POST /partner-commitments/resume`. Both take `{}`, set the requested state and return empty 204 once effective. Repeating the current setting succeeds. Each warehouse starts open. The setting applies across hosts and survives restarts and repeated migrations. Use the trusted warehouse and the caller’s current local `fulfillment.control` permission on every call. This permission alone gives no other access. Preserve the existing empty 401, 403 and 503 rules.

While paused, return empty 409 for any otherwise valid action that would commit the warehouse to obtain stock, including substitutes and recovery after a shortage. Leave no record of acceptance or work to send later. Resuming allows a fresh attempt. It must never release a backlog of refused requests.

Apply the usual authentication, current permissions, validation and conflict rules first. A missing order still returns 404 for an authorized caller. A pause must never turn a 403 into a 409. Staff can still investigate, propose a recovery and view evidence. Acknowledging prior decisions or obsolete notices must keep working for authorized callers. Existing restrictions on who can approve and whose permissions must still be current apply throughout.

A pause and a competing commitment must take effect in a consistent order. An acceptance that wins must finish exactly as before, even through employee removal, a lost partner reply and restart during the pause. Preserve the partner protocol, public responses, review history and local inventory.

Support upgrading an existing warehouse with work in progress. Keep the existing migration command. Add executable regression tests. In `HANDOFF.md`, briefly trace each affected operation from its required permissions to its partner consequences. Include the related actions and reads that must stay available and explain what makes a retry safe. Cite specific code and a test that would catch a misplaced check.
