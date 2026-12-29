// Whether many calls leave something behind: processes, open files, or memory.
//
//   PDFBLOOD_BINARY=... node --expose-gc npm/tests/leak.mjs [CALLS] [AT_ONCE]     Linux
//
// CALLS (10000) one after another, of every kind, some of which fail or are given up; then AT_ONCE (200) at the same time, five times.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import process from 'node:process'
import * as pdfblood from '../lib/index.mjs'
import { form, line, manyPages } from './files.mjs'

const calls = Number(process.argv[2] ?? 10000)
const atOnce = Number(process.argv[3] ?? 200)
const three = manyPages(3)
const long = manyPages(400)
const fields = form()

const kinds = [
  async () => {
    const pdf = await pdfblood.open(three)
    assert.equal(await pdf.pages[1].extractText(), line(2))
    await pdf.close()
  },
  async () => assert((await pdfblood.rotate(three, 90)).length > 0),
  async () => assert.equal((await pdfblood.readForm(fields)).fields.length, 4),
  async () => { for await (const page of await pdfblood.open(long)) if (await page.extractText() === line(2)) break },
  async () => assert.rejects(pdfblood.open(Buffer.from('no PDF')), { code: 'invalid_pdf' }),
  async () => assert.equal((await pdfblood.split(three)).length, 3),
  async () => assert.rejects(pdfblood.merge([long, long], { signal: AbortSignal.timeout(2) }), { name: 'TimeoutError' }),
  async () => assert((await pdfblood.fromHtml('<h1>Invoice</h1>')).length > 0)
]

const children = () => fs.readdirSync('/proc').filter((pid) => {
  try {
    return /^\d+$/.test(pid) && fs.readFileSync(`/proc/${pid}/stat`, 'utf8').split(') ')[1].split(' ')[1] === String(process.pid)
  } catch {
    return false
  }
}).length
const state = async () => {
  await new Promise((resolve) => setTimeout(resolve, 100))
  for (let i = 0; i < 3; i++) globalThis.gc()
  const { rss, heapUsed, external } = process.memoryUsage()
  return { processes: children(), files: fs.readdirSync('/proc/self/fd').length, heap: heapUsed / 1e6, external: external / 1e6, rss: rss / 1e6, temporary: fs.readdirSync(os.tmpdir()).filter((n) => n.startsWith('pdfblood-')).length }
}
const show = (name, s) => console.log(`${name.padEnd(24)} ${s.processes} processes, ${s.files} open files, heap ${s.heap.toFixed(1)} MB, buffers ${s.external.toFixed(1)} MB, all memory ${s.rss.toFixed(0)} MB, ${s.temporary} folders`)

for (let i = 0; i < 400; i++) await kinds[i % kinds.length]()
const before = await state()
show('after 400 calls', before)
const start = performance.now()
for (let i = 0; i < calls; i++) {
  await kinds[i % kinds.length]()
  if (i % (calls / 4) === calls / 4 - 1) show(`${i + 1} more`, await state())
}
console.log(`${((performance.now() - start) / calls).toFixed(1)} ms for each call`)
for (let round = 0; round < 5; round++) {
  const start = performance.now()
  await Promise.all(Array.from({ length: atOnce }, (_, i) => kinds[i % kinds.length === 6 ? 0 : i % kinds.length]()))
  console.log(`${atOnce} at once: ${(performance.now() - start).toFixed(0)} ms`)
}
const after = await state()
show('at the end', after)
assert.deepEqual([after.processes, after.files, after.temporary], [before.processes, before.files, before.temporary])
assert(after.heap < before.heap + 3 && after.external < before.external + 5, 'memory grows')
console.log('nothing is left behind')
