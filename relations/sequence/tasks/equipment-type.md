# Project optional EquipmentType

Add an optional `EquipmentType` string to the equipment input and Load Search result. When a load has matching equipment with a type, return that exact type. Return null when the equipment has no type or the load has no equipment. Preserve existing Load Search behavior, including result order and identity, failure on a dangling equipment ID or missing Customer, and the output of the customer-only summary. Keep the application and visible tests passing.
