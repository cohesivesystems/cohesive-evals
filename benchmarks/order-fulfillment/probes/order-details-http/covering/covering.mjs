// Only used with the disposable reservation fixtures after shuffled expansion.
export async function changeLayout(db, command) {
  const conventional = (await db.query("SELECT to_regclass('public.reservations') IS NOT NULL AS found")).rows[0].found
  const table = conventional ? 'reservations' : 'cohesive_reservations'
  const id = conventional ? 'id' : 'reservation_id'
  if (command === 'vacuum') {
    await db.exec(`VACUUM public.${table}`)
    return true
  }
  if (command === 'churn') {
    // Clear visibility bits by updating one unrelated tuple per heap page.
    // The measured reservations stay in their original physical locations.
    const sql = `WITH dirty AS (
      SELECT DISTINCT ON (block) id FROM (
        SELECT ${id} AS id, split_part(trim(leading '(' FROM ctid::text), ',', 1)::int AS block
        FROM public.${table} WHERE order_id LIKE 'bg-%'
      ) candidates ORDER BY block, id
    ), touched AS (
      UPDATE public.${table} SET quantity = quantity
      WHERE ${id} IN (SELECT id FROM dirty) AND order_id LIKE 'bg-%' RETURNING 1
    ) SELECT count(*)::int AS changed FROM touched`
    return (await db.query(sql)).rows[0].changed
  }
  if (!['plain', 'cover'].includes(command)) throw Error(command)
  const include = command === 'cover' ? ` INCLUDE (${id}, sku, quantity)` : ''
  // Rebuild both alternatives on the same heap and with identical statistics.
  await db.exec(`DROP INDEX public.reservations_by_order;
    CREATE INDEX reservations_by_order ON public.${table} (order_id)${include};`)
  return (await db.query(`SELECT i.indexdef AS ddl,
    pg_relation_size('public.reservations_by_order')::int AS "indexBytes",
    pg_relation_size(t.oid)::int AS "heapBytes", t.relpages AS pages,
    t.relallvisible AS visible
    FROM pg_indexes i, pg_class t WHERE t.oid='public.${table}'::regclass
    AND i.schemaname='public' AND i.tablename='${table}'
    AND i.indexname='reservations_by_order'`)).rows[0]
}
