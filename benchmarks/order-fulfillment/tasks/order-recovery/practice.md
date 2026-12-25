# Additional constraint for the event-sourced arm

From cutover, each order's authoritative history must be a durable, append-only, ordered stream. An opening entry may represent the complete state inherited from the earlier application. Commit each accepted state change with its entry. Reject stale projections. Repair solely from that stream with current records absent. Detect a missing interior entry and refuse partial repair. State replacements, patches and business events are all acceptable. Describe which you use.
