-- Run during the one-time upgrade from the admitted, path-sensitive machine shape.
-- Retain the old publication for rollback and exact result comparison after full resync.
DO $migration$
DECLARE
    previous text := 'cohesive.materializedRows/v1/B272E71E369AAD8E0AC56876B2A5C7E6CF0833EB505A329F907CEB29877AB7D7';
    archive regclass := to_regclass('public.order_shippable_before_shape_upgrade');
BEGIN
    IF archive IS NOT NULL THEN
        IF obj_description(archive, 'pg_class') IS DISTINCT FROM previous THEN
            RAISE EXCEPTION 'Unexpected archived projection owner';
        END IF;
        RETURN;
    END IF;
    LOCK TABLE public.order_shippable IN ACCESS EXCLUSIVE MODE;
    IF obj_description('public.order_shippable'::regclass, 'pg_class') IS DISTINCT FROM previous THEN
        RAISE EXCEPTION 'Unexpected source projection owner';
    END IF;
    ALTER TABLE public.order_shippable RENAME TO order_shippable_before_shape_upgrade;
END;
$migration$;
