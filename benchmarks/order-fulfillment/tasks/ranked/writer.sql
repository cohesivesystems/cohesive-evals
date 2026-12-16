CREATE TABLE picking_assignment(order_id text PRIMARY KEY, location text NOT NULL, priority integer NOT NULL);
CREATE TABLE picking_line(id text PRIMARY KEY, order_id text NOT NULL, sku text NOT NULL, quantity integer NOT NULL CHECK (quantity > 0));
CREATE TABLE picking_stock(location text NOT NULL, sku text NOT NULL, units integer NOT NULL CHECK (units >= 0), PRIMARY KEY(location,sku));
