## 22 · Layered equipment names

Two new independently corrected PostgreSQL histories apply only to AdditionalEquipment.
For each assignment use the first available name in this order.

1. Existing EquipmentName by EquipmentId and Market
2. UnitName by assignment EquipmentId, even without a Market or equipment catalog row
3. MarketName by assignment Market, even without a catalog row
4. Current catalog type name as before

Each history independently applies stage 21 at AssignedAt. Choose latest start first, then test the exclusive end. A gap falls through to the next layer. Empty names win. A missing key skips only the affected lookups. A missing time skips all histories. Primary equipment and Route Search stay unchanged.

Apply the same stage 21 owner rule independently to each history, partitioned by its own key(s). Always refresh its exact owners even when masked by a higher layer. Only starts in that history and partition bound the successor window. Continue to page distinct roots, read only bounded page inputs, handle both images, rollback and retry atomically and preserve unrelated output isolation. No SDK or host changes.
