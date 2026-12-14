// Reuse the exact layout script on a fresh container owned by verification_run.
import {execFileSync} from 'node:child_process'
import {layout} from './layout.mjs'

const container = process.argv[2]
if (!/^order-details-[0-9a-f]{12}$/.test(container)) throw Error('Unexpected fixture')
function psql(sql) {
  return execFileSync('docker', ['exec', container, 'psql', '-XqAt', '-U', 'postgres',
    '-v', 'ON_ERROR_STOP=1', '-c', sql], {encoding:'utf8',timeout:60000})
}
const db = {
  query(sql) {
    return {rows:JSON.parse(psql(`SELECT coalesce(json_agg(q),'[]'::json) FROM (${sql}) AS q`))}
  },
  exec(sql) { psql(sql) }
}
console.log(JSON.stringify(await layout(db, 'expand')))
