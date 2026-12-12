# Materialize ordered stops

Include a `Stops` collection in every Load Search result. Add stop rows to the input with `Id`, `LoadId`, and an integer `Sequence`. Stop IDs are unique within each load. Return each matching stop's `Id` and `Sequence`, ordered by ascending sequence and then by ordinal stop ID. Loads without stops have an empty collection. Ignore stops for loads outside the input search set. Preserve one result per successful load, the existing load order, Equipment values, required-relation failures, and the customer-only summary.
