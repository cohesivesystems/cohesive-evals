"""Provision identical logical copies of the inherited order using each verified native schema."""
from client import SIZE

# The physical index and receipt choices belong to the implementations. Only add data.
SETUP = {
    "conventional": """
        INSERT INTO orders(id,status,shipping_hold,remaining,released)
            SELECT id,'Packed',true,2,1 FROM cases;
        INSERT INTO inventory(sku,available) SELECT sku,7 FROM cases;
        INSERT INTO reservations(id,order_id,sku,quantity) SELECT line,id,sku,3 FROM cases;""",
    "cohesive": """
        INSERT INTO cohesive_orders(order_id,partition_key,status,shipping_hold,remaining,released,observation_version)
            SELECT id,'local','Packed',true,2,1,4 FROM cases;
        INSERT INTO cohesive_inventory(partition_key,sku,available,max_per_order,observation_version)
            SELECT 'local',sku,7,2147483647,0 FROM cases;
        INSERT INTO cohesive_reservations(partition_key,reservation_id,order_id,sku,quantity,observation_version)
            SELECT 'local',line,id,sku,3,0 FROM cases;""",
    "lean-rust": """
        INSERT INTO cohesive.entities(root,key,route,version,body)
        SELECT root, c.id, route, version, body || jsonb_build_object('id',c.id)
            FROM cohesive.entities e CROSS JOIN cases c WHERE e.key='legacy'
        UNION ALL
        SELECT root, c.sku, route, version, body || jsonb_build_object('sku',c.sku)
            FROM cohesive.entities e CROSS JOIN cases c WHERE e.key='widget'
        UNION ALL
        SELECT root, c.line, route, version,
               body || jsonb_build_object('id',c.line,'orderId',c.id,'sku',c.sku)
            FROM cohesive.entities e CROSS JOIN cases c WHERE e.key='res-legacy';""",
}

READ = {
    "conventional": """
        SELECT json_build_array(o.id, o.status, o.remaining, o.shipping_hold, o.released, coalesce(o.cancelled_remainder,0),
               r.id, r.sku, r.quantity, i.available)
          FROM orders o JOIN reservations r ON o.id=r.order_id JOIN inventory i USING(sku)""",
    "cohesive": """
        SELECT json_build_array(order_id, status, remaining, shipping_hold, released, cancelled_units,
               reservation_id, sku, quantity, available)
          FROM cohesive_orders JOIN cohesive_reservations USING(order_id,partition_key)
               JOIN cohesive_inventory USING(sku,partition_key)""",
    "lean-rust": """
        SELECT json_build_array(o.key, o.body->>'status', (o.body->>'remaining')::int, (o.body->>'held')::boolean,
               (o.body->>'released')::int, (o.body->>'cancelledQuantity')::int,
               r.key, i.key, (r.body->>'quantity')::int, (i.body->>'available')::int)
          FROM cohesive.entities o JOIN cohesive.entities r ON r.body->>'orderId'=o.key
               JOIN cohesive.entities i ON r.body->>'sku'=i.key
         WHERE o.root='example/order' AND r.root='example/reservation' AND i.root='example/inventory'""",
}


def setup(arm, copies=2 * SIZE, *, explain=False):
    """Create one independent order and SKU per first cancellation, including warmups."""
    return f"""
        CREATE TEMP TABLE cases AS SELECT 'item'||n AS id,'sku'||n AS sku,'line'||n AS line
          FROM generate_series(0,{copies - 1}) n;
        {"EXPLAIN (ANALYZE, WAL, TIMING OFF, FORMAT JSON)" if explain else ""}
        {SETUP[arm]}
        ANALYZE;
    """


def check(arm, rows, finished, copies=2 * SIZE):
    """Require exact order, reservation and stock values before and after, including the untouched parent."""
    expected = [["legacy", "Packed", 2, True, 1, 0, "res-legacy", "widget", 3, 7]]
    state = ["Cancelled", 0, False, 0, 2] if finished else ["Packed", 2, True, 1, 0]
    expected.extend([f"item{i}", *state, f"line{i}", f"sku{i}", 3, 9 if finished else 7]
                    for i in range(2 * SIZE))
    # Additional background orders must remain entirely unchanged.
    expected.extend([f"item{i}", "Packed", 2, True, 1, 0, f"line{i}", f"sku{i}", 3, 7]
                    for i in range(2 * SIZE, copies))
    if sorted(rows) != sorted(expected):
        raise ValueError(f"{arm} physical ledger mismatch, finished={finished}, rows={len(rows)}, first={rows[:2]}")
