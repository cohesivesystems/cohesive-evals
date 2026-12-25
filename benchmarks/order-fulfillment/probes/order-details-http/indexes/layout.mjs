// Operates only on the two disposable Order Details schemas.
import {backgroundOrders} from "./fixture.mjs"

export async function layout(db, command) {
  const conventional = (await db.query("SELECT to_regclass('public.reservations') IS NOT NULL AS found")).rows[0].found
  const orders = conventional ? 'orders' : 'cohesive_orders'
  const children = conventional ? 'reservations' : 'cohesive_reservations'
  const orderKey = conventional ? 'id' : 'order_id'
  const childKey = conventional ? 'id' : 'reservation_id'
  const definition = async () => (await db.query(`SELECT indexdef FROM pg_indexes
    WHERE schemaname='public' AND tablename='${children}' AND indexname='reservations_by_order'`)).rows[0]?.indexdef
  if (command === 'expand') {
    const ddl = await definition()
    if (ddl !== `CREATE INDEX reservations_by_order ON public.${children} USING btree (order_id)`) throw Error(String(ddl))
    // Clone complete seeded rows, retaining the mapped partition and version fields.
    await db.exec(`
      INSERT INTO ${orders}
      SELECT (jsonb_populate_record(o,jsonb_build_object('${orderKey}','bg-'||i))).*
      FROM ${orders} o CROSS JOIN generate_series(1,${backgroundOrders}) i WHERE o.${orderKey}='small';
      CREATE TEMP TABLE expanded AS SELECT * FROM ${children};
      INSERT INTO expanded
      SELECT (jsonb_populate_record(r,jsonb_build_object('${childKey}','bg-'||i||'-'||r.${childKey},'order_id','bg-'||i))).*
      FROM ${children} r CROSS JOIN generate_series(1,${backgroundOrders}) i WHERE r.order_id='small';
      TRUNCATE ${children};
      INSERT INTO ${children} SELECT * FROM expanded ORDER BY md5(${childKey});
      DROP TABLE expanded;
      ANALYZE;
    `)
    return {ddl, ... (await db.query(`SELECT count(*)::int AS reservations, count(distinct order_id)::int AS parents FROM ${children}`)).rows[0]}
  }
  if (command === 'scan') await db.exec('DROP INDEX IF EXISTS public.reservations_by_order')
  else if (command === 'index') {
    if (!await definition()) await db.exec(`CREATE INDEX reservations_by_order ON ${children} (order_id)`)
  } else throw Error(command)
  return {indexed: Boolean(await definition())}
}

export async function preparedPlan(db, {sql,key}) {
  const {rows} = await db.query('SELECT name, generic_plans, custom_plans FROM pg_prepared_statements WHERE statement=$1',[sql])
  if (rows.length !== 1 || !/^\w+$/.test(rows[0].name) || !['small','wide'].includes(key)) throw Error(String(rows.length))
  const {name,generic_plans,custom_plans} = rows[0]
  const args = sql.includes('cohesive_orders') ? `'${key}','local'` + (sql.includes('$3') ? ',true,true' : '') + (sql.endsWith('LIMIT $5') ? ',2147483647' : '') : `'${key}'`
  const plan = await db.query(`EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) EXECUTE "${name}"(${args})`)
  return {generic:Number(generic_plans),custom:Number(custom_plans),...plan.rows[0]['QUERY PLAN'][0]}
}

// Plan-only counterfactuals on a separate disposable host, after capturing the actual query.
export async function alternatives(db, sql) {
  // Normalize either compiler revision to the original diagnostic control.
  if (sql.endsWith('LIMIT 2147483647')) {
    for (const slot of ['$1','$2']) {
      const rhs = `(${slot} COLLATE "C")`
      sql = sql.replace(` = ${rhs}`, ` IS NOT DISTINCT FROM ${rhs}`)
    }
    sql = sql.slice(0,-10)+'$5'
  }
  if (sql.split(' IS NOT DISTINCT FROM ').length !== 3 || !sql.endsWith('LIMIT $5')) throw Error('Unexpected query')
  const results = {}
  await db.exec('SET plan_cache_mode=force_generic_plan')
  for (const equality of [false,true]) {
    for (const literal of [false,true]) {
      let query = equality ? sql.replaceAll(' IS NOT DISTINCT FROM ', ' = ') : sql
      if (literal) query = query.slice(0,-2)+'2147483647'
      const types = 'text,text,boolean,boolean'+(literal ? '' : ',integer')
      const args = "'wide','local',true,true"+(literal ? '' : ',2147483647')
      await db.exec(`PREPARE diagnostic(${types}) AS ${query}`)
      const result = await db.query(`EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) EXECUTE diagnostic(${args})`)
      results[(equality?'equal':'original')+(literal?'Literal':'Parameter')] = result.rows[0]['QUERY PLAN'][0]
      await db.exec('DEALLOCATE diagnostic')
    }
  }
  return results
}
