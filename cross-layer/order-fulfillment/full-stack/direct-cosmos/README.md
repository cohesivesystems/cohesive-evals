# Retire PostgreSQL from warehouse publication

This is an extracted warehouse service experiment starting from the quiescent #143 upgrade checkpoint. The organization owns the relay. The service consumes its existing topic and group cursors. The writer sends stock changes in the same partition as the affected assignments. The stock notification is a separate input to the search subscriber. Search publishes through the existing alias. Review history starts with IDs 3, 4, 5, 7, 8 and 9. Other fulfillment endpoints are outside this service.

Freeze the three source checkpoints, Kafka records and Elasticsearch snapshots from #143. Add two units of x at A and B and one archive unit at H. Compare every ordered row with the independent page oracle. Move P020-0 to P001, reverse it and move again. Pause each consumer separately. Replay older delivery IDs at new offsets, crash and resume, and check H's version. Drop stock below demand and restore it. Rebuild from the authoritative documents. Require the same five-second active delivery bound. Keep the existing logical query for a portability check. Record local processing separately from database pushdown.

Conventional, Cohesive and Cohesive with semantic MCP use the same product contract. Report frozen author output separately from development references.
