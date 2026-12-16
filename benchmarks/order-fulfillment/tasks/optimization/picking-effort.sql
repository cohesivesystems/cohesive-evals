CREATE TABLE picking_effort(order_id text PRIMARY KEY, minutes integer NOT NULL CHECK(minutes>0));
