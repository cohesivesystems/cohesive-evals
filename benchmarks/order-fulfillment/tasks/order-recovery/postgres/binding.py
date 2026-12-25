"""PostgreSQL recovery bindings for the two single-warehouse H1 schemas."""

from pathlib import Path

HERE = Path(__file__).resolve().parent
LAYOUT = {
    "conventional": ("orders", "id", "capture_order_change"),
    "postgres": ("cohesive_orders", "order_id", "cohesive_entity_audit"),
}
WRITE = {
    "open": "UPDATE order_recovery SET image = to_jsonb(NEW) WHERE subject = OLD.@id;",
    "stream": "INSERT INTO order_recovery VALUES (NEW.@id, head.position + 1, to_jsonb(NEW));",
}


def installation(store, design):
    """Render only the fixed schema names and the selected retention policy, with no request data."""
    table, key, audit = LAYOUT[store]
    if design == "events":
        script = (HERE.parent / "events/events.sql").read_text()
        cancelled = "cancelled_remainder" if store == "conventional" else "cancelled_units"
        return (script.replace("@guard", (HERE / "append_only.sql").read_text())
                .replace("@orders", table).replace("@id", key).replace("@audit", audit)
                .replace("@cancelled", cancelled))
    script = (HERE / "recovery.sql").read_text()
    guard = (HERE / "append_only.sql").read_text() if design == "stream" else ""
    return (script.replace("@guard", guard).replace("@record", WRITE[design]).replace("@orders", table)
            .replace("@id", key).replace("@audit", audit))
