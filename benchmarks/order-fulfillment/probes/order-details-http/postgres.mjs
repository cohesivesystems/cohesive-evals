import {createInterface} from 'node:readline'
import {PGlite} from '@electric-sql/pglite'
import {PGLiteSocketServer} from '@electric-sql/pglite-socket'

// One disposable database per application. Inspect just one untimed request.
const db = await PGlite.create()
const server = new PGLiteSocketServer({db, host:'127.0.0.1', port:0, maxConnections:1})
await server.start()
const send = value => console.log(JSON.stringify(value))
send({address:server.getServerConn(), version:(await db.query('SELECT version() AS v')).rows[0].v})
const execute = db.execProtocolRawStream
let trace, chunks
for await (const command of createInterface({input:process.stdin})) {
  if (command === 'trace' || command === 'wire') {
    chunks = command === 'wire' ? [] : null
    trace = {statements:[], executes:0, binds:[]}
    db.execProtocolRawStream = function (message, options) {
      const type = String.fromCharCode(message[0])
      if (type === 'P') {
        const start = message.indexOf(0,5) + 1
        trace.statements.push(new TextDecoder().decode(message.subarray(start,message.indexOf(0,start))))
      }
      if (type === 'E') trace.executes++
      if (type === 'B') trace.binds.push(Buffer.from(message).toString('hex'))
      if (chunks) {
        const receive = options.onRawData
        options = {...options, onRawData(data) { chunks.push(Buffer.from(data)); return receive(data) }}
      }
      return execute.call(this,message,options)
    }
    send(true)
  } else if (command === 'stop') {
    db.execProtocolRawStream = execute
    if (chunks) {
      const {sizes} = await import('./wire.mjs')
      trace.wire = sizes(chunks)
      chunks = null
    }
    send(trace)
  } else if (command.startsWith('explain ')) {
    const {sql,params,paramTypes} = JSON.parse(command.slice(8))
    const result = await db.query('EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) '+sql,params,{paramTypes})
    send(result.rows[0]['QUERY PLAN'][0])
  } else if (['expand','scan','index'].includes(command)) {
    const {layout} = await import('./layout.mjs')
    send(await layout(db, command))
  } else if (command.startsWith('prepared ')) {
    const {preparedPlan} = await import('./layout.mjs')
    send(await preparedPlan(db, JSON.parse(command.slice(9))))
  } else if (['plain','cover','vacuum','churn'].includes(command)) {
    const {changeLayout} = await import('./covering.mjs')
    send(await changeLayout(db, command))
  } else if (command === 'alternatives') {
    const {alternatives} = await import('./layout.mjs')
    send(await alternatives(db, trace.statements[0]))
  } else if (command === 'analyze') {
    await db.exec('ANALYZE')
    send(true)
  } else if (command === 'quit') break
}
await server.stop()
await db.close()
