// How long the import and the tables of a one-page file take. Also with bun, and deno run -A.
//
//   PDFBLOOD_BINARY=... node npm/tests/speed.mjs
//
// The import is timed in processes of their own, since a process imports once; the first call after it is counted too.
import { spawnSync } from 'node:child_process'
import os from 'node:os'
import path from 'node:path'
import process from 'node:process'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const file = path.join(here, '..', '..', 'tests', 'cases', 'A3-invoice.pdf')
const median = (list) => list.sort((a, b) => a - b)[list.length >> 1]
const ms = (value) => `${value.toFixed(1)} ms`

if (process.argv[2] === 'one') {
  const start = performance.now()
  const { open } = await import('../lib/index.mjs')
  const loaded = performance.now()
  const tables = async () => {
    const pdf = await open(file)
    const [table] = await pdf.pages[0].extractTables()
    await pdf.close()
    if (table.length < 2) throw new Error('no table')
  }
  await tables()
  const first = performance.now()
  const rest = []
  for (let i = 0; i < 40; i++) {
    const before = performance.now()
    await tables()
    rest.push(performance.now() - before)
  }
  console.log(JSON.stringify([loaded - start, first - loaded, median(rest)]))
} else {
  const deno = process.versions.deno ? ['run', '-A'] : []
  const runs = Array.from({ length: 15 }, () => JSON.parse(spawnSync(process.execPath, [...deno, fileURLToPath(import.meta.url), 'one']).stdout.toString()))
  const [load, first, rest] = [0, 1, 2].map((i) => median(runs.map((run) => run[i])))
  const engine = process.versions.bun ? `Bun ${process.versions.bun}` : process.versions.deno ? `Deno ${process.versions.deno}` : `Node.js ${process.versions.node}`
  console.log(`${engine}: import ${ms(load)}; tables of a one-page file: the first time ${ms(first)}, then ${ms(rest)}; load of the computer ${os.loadavg()[0].toFixed(1)}`)
}
