// Include connection reset traffic in responseBytes. Prepared connections
// can emit an earlier SELECT during reset, so isolate the final result set.
export function sizes(chunks) {
  const data = Buffer.concat(chunks)
  let rows = 0, rowBytes = 0, result
  const commands = []
  for (let i = 0; i < data.length;) {
    const size = data.readUInt32BE(i+1)+1
    if (size < 5 || i+size > data.length) throw Error('Incomplete PostgreSQL frame')
    const type = String.fromCharCode(data[i])
    if (type === 'D') { rows++; rowBytes += size }
    if (type === 'C') {
      const tag = data.toString('utf8', i+5, i+size-1)
      commands.push(tag)
      result = {rows, rowBytes}
      rows = rowBytes = 0
    }
    i += size
  }
  if (!result || rows || commands.at(-1) !== 'SELECT '+result.rows)
    throw Error('Missing or incomplete SELECT result')
  return {...result, responseBytes:data.length, commands}
}
