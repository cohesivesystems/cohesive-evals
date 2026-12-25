-- The exact temporal adapter needs finite instants inside the CLR range.
ALTER TABLE report_manifest ADD CONSTRAINT report_manifest_time_domain CHECK (
    created_at >= '0001-01-01 00:00:00+00' AND promised_at < '10000-01-01 00:00:00+00');
ALTER TABLE report_delivery ADD CONSTRAINT report_delivery_time_domain CHECK (
    effective_at >= '0001-01-01 00:00:00+00' AND effective_at < '10000-01-01 00:00:00+00');
CREATE VIEW analytic_warehouse AS SELECT site COLLATE "C" AS site,time_zone FROM report_warehouse;
CREATE VIEW analytic_manifest AS SELECT order_id COLLATE "C" AS order_id,site COLLATE "C" AS site,quantity,created_at,promised_at FROM report_manifest;
CREATE VIEW analytic_delivery AS SELECT delivery_id,event_id,order_id COLLATE "C" AS order_id,kind,units,effective_at FROM report_delivery;
