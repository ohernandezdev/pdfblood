// Tests of the library as WebAssembly: the same calls as with the program, in every place that is here.
//
//   scripts/wasm.sh && PDFBLOOD_BINARY=./pdfblood node npm/tests/wasm.mjs [PLACE]...
//
// PLACE is node, bun=PATH, deno=PATH, workerd=PATH, chromium=PATH or firefox=PATH; node alone without any. The browsers are started
// without a window and with a profile of their own.
import { execFileSync, spawn } from 'node:child_process'
import fs from 'node:fs'
import http from 'node:http'
import os from 'node:os'
import path from 'node:path'
import process from 'node:process'
import { fileURLToPath } from 'node:url'
import zlib from 'node:zlib'
import { links, tooManyRules } from './files.mjs'
import { answers, settled } from './wasm-calls.mjs'

const here = path.dirname(fileURLToPath(import.meta.url))
const root = path.join(here, '..', '..')
const wasm = path.join(root, 'npm', 'wasm')
const cases = (name) => fs.readFileSync(path.join(root, 'tests', 'cases', name))

/** A small file with a page of three hundred megabytes. */
function bomb () {
  const page = zlib.deflateSync(Buffer.alloc(300_000_000, 'BT (a) Tj ET '), { level: 9 })
  const objects = ['<</Type/Catalog/Pages 2 0 R>>', '<</Type/Pages/Kids[3 0 R]/Count 1>>', '<</Type/Page/Parent 2 0 R/MediaBox[0 0 99 99]/Contents 4 0 R>>']
  const parts = [Buffer.from('%PDF-1.7\n'), ...objects.map((o, i) => Buffer.from(`${i + 1} 0 obj\n${o}\nendobj\n`)), Buffer.from(`4 0 obj\n<</Filter/FlateDecode/Length ${page.length}>>stream\n`), page, Buffer.from('\nendstream\nendobj\ntrailer\n<</Size 5/Root 1 0 R>>\n%%EOF\n')]
  return Buffer.concat(parts)
}

/** Pages of text whose first letter stands for a byte order mark. */
function long (count) {
  const map = '/CIDInit /ProcSet findresource begin begincmap 1 begincodespacerange <00> <ff> endcodespacerange 2 beginbfchar <41> <feff> <42> <0042> endbfchar endcmap end'
  const text = `BT /F 9 Tf 20 700 Td 10 TL (ABBB) Tj ${'T* (BBB BBB BBBBB BB) Tj '.repeat(50)} ET`
  const stream = (s) => `<</Length ${s.length}>>stream\n${s}\nendstream`
  const objects = ['<</Type/Catalog/Pages 2 0 R>>', `<</Type/Pages/Count ${count}/Kids[${Array.from({ length: count }, (_, i) => `${i + 6} 0 R`).join(' ')}]>>`,
    '<</Type/Font/Subtype/Type1/BaseFont/Helvetica/ToUnicode 5 0 R>>', stream(text), stream(map), ...Array.from({ length: count }, () => '<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Resources<</Font<</F 3 0 R>>>>/Contents 4 0 R>>')]
  return Buffer.from(`%PDF-1.7\n${objects.map((o, i) => `${i + 1} 0 obj\n${o}\nendobj\n`).join('')}trailer\n<</Size ${objects.length + 1}/Root 1 0 R>>\n%%EOF\n`)
}

const files = {
  'long.pdf': long(40),
  'links.pdf': links(),
  ...Object.fromEntries(fs.readdirSync(path.join(root, 'tests', 'cases')).filter((n) => /^[A-Z][0-9]+-.*\.pdf$/.test(n)).filter((n, i) => i % 6 === 0 || /^(A3-invoice|A8-two-pages|A26-accounts|Y9-tables|N1-filled-form)\.pdf$/.test(n)).map((n) => [n, cases(n)])),
  'logo.png': fs.readFileSync(path.join(root, 'tests', 'paint', 'tile.png')),
  'font.ttf': fs.readFileSync(path.join(root, 'tests', 'fonts', 'axis.ttf')),
  'page.html': fs.readFileSync(path.join(root, 'tests', 'html', 'shop-invoice.html')),
  'locked.pdf': cases('D7-password-pdfdoc.pdf'),
  'invoice.xml': cases('invoice.xml'),
  'invoice.html': cases('invoice.html')
}
// a view of memory of its own each: some places look at the whole of it
const own = Object.fromEntries(Object.entries(files).map(([name, data]) => [name, new Uint8Array(data)]))
const want = await answers(await import('../lib/index.mjs'), own)
const packed = JSON.stringify({ files: Object.fromEntries(Object.entries({ ...files, bomb: bomb(), rules: tooManyRules(2) }).map(([name, data]) => [name, Buffer.from(data).toString('base64')])) })

const RUN = `
import { answers, faults } from './wasm-calls.mjs'
export async function run (lib, packed) {
  const files = Object.fromEntries(Object.entries(packed.files).map(([name, text]) => [name, Uint8Array.from(atob(text), (c) => c.charCodeAt(0))]))
  const start = performance.now()
  const got = await answers(lib, files)
  return { got, problems: await faults(lib, files), took: Math.round(performance.now() - start) }
}
`
// `require` takes another file, from the package as it is
const { createRequire } = await import('node:module')
const required = createRequire(import.meta.url)(path.join(wasm, 'index.js'))
if (Buffer.compare(await required.fromHtml('<h1>Invoice 17'), await (await import('../wasm/node.mjs')).fromHtml('<h1>Invoice 17')) !== 0) throw new Error('`require` gives something else')

const work = fs.mkdtempSync(path.join(os.tmpdir(), 'pdfblood-wasm-'))
fs.cpSync(wasm, path.join(work, 'wasm'), { recursive: true })
// Chromium has a rule for modules of more than 8 MB. Ours has to pass it, whatever its size is today: a section that says nothing makes it larger
const filling = 9 << 20
fs.appendFileSync(path.join(work, 'wasm', 'pdfblood.wasm'), Buffer.concat([Buffer.from([0, filling & 127 | 128, filling >> 7 & 127 | 128, filling >> 14 & 127 | 128, filling >> 21, 1, 120]), Buffer.alloc(filling - 2)]))
fs.cpSync(path.join(here, 'wasm-calls.mjs'), path.join(work, 'wasm-calls.mjs'))
fs.writeFileSync(path.join(work, 'run.mjs'), RUN)
fs.writeFileSync(path.join(work, 'files.json'), packed)

/** What a program prints; it is ended after two minutes. */
const output = (program, args, options = {}) => new Promise((resolve, reject) => {
  const child = spawn(program, args, { cwd: work, stdio: ['ignore', 'pipe', 'inherit'], timeout: 120_000, ...options })
  const parts = []
  child.stdout.on('data', (part) => parts.push(part))
  child.on('error', reject)
  child.on('close', (status) => status === 0 ? resolve(Buffer.concat(parts).toString()) : reject(new Error(`${program} ended with ${status}`)))
})

fs.writeFileSync(path.join(work, 'file.mjs'), `
import { readFileSync } from 'node:fs'
import { run } from './run.mjs'
import * as lib from './wasm/node.mjs'
console.log(JSON.stringify(await run(lib, JSON.parse(readFileSync(new URL('files.json', import.meta.url), 'utf8')))))
`)

async function workerd (program) {
  fs.writeFileSync(path.join(work, 'worker.mjs'), `
import { run } from './run.mjs'
import * as lib from './wasm/workerd.mjs'
export default { async fetch (request) { return Response.json(await run(lib, await request.json())) } }
`)
  const modules = ['worker.mjs', 'run.mjs', 'wasm-calls.mjs', 'wasm/workerd.mjs', 'wasm/core.mjs'].map((name) => `(name = "${name}", esModule = embed "${name}")`)
  const port = await free()
  // as it is without any flag of compatibility with Node.js
  fs.writeFileSync(path.join(work, 'config.capnp'), `using Workerd = import "/workerd/workerd.capnp";
const config :Workerd.Config = (services = [(name = "main", worker = (modules = [${modules.join(', ')}, (name = "wasm/pdfblood.wasm", wasm = embed "wasm/pdfblood.wasm")], compatibilityDate = "2026-11-01"))],
  sockets = [(name = "http", address = "127.0.0.1:${port}", http = (), service = "main")]);`)
  const child = spawn(program, ['serve', 'config.capnp'], { cwd: work, stdio: 'inherit' })
  try {
    for (let i = 0; ; i++) {
      try {
        return await (await fetch(`http://127.0.0.1:${port}`, { method: 'POST', body: packed })).text()
      } catch (error) {
        if (i === 100 || error.cause?.code !== 'ECONNREFUSED') throw error
        await new Promise((resolve) => setTimeout(resolve, 50))
      }
    }
  } finally {
    child.kill()
  }
}

const free = () => new Promise((resolve) => {
  const server = http.createServer().listen(0, '127.0.0.1', () => {
    const { port } = server.address()
    server.close(() => resolve(port))
  })
})

/** A page that makes the calls and sends what it got. */
async function browser (program, argsFor) {
  const types = { '.mjs': 'text/javascript', '.wasm': 'application/wasm', '.json': 'application/json', '.html': 'text/html' }
  fs.writeFileSync(path.join(work, 'index.html'), `<!doctype html><script type="module">
import { run } from './run.mjs'
import * as lib from './wasm/browser.mjs'
let got
try { got = await run(lib, await (await fetch('files.json')).json()) } catch (error) { got = { problems: [String(error?.stack ?? error)], got: {} } }
await fetch('/done', { method: 'POST', body: JSON.stringify(got) })
</script>`)
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'pdfblood-browser-'))
  let child
  try {
    return await new Promise((resolve, reject) => {
      const server = http.createServer((request, response) => {
        if (request.url === '/done') {
          const parts = []
          request.on('data', (part) => parts.push(part)).on('end', () => {
            response.end()
            server.close()
            server.closeAllConnections()
            clearTimeout(late)
            resolve(Buffer.concat(parts).toString())
          })
          return
        }
        const file = path.join(work, path.normalize(request.url === '/' ? 'index.html' : request.url))
        if (!file.startsWith(work + path.sep) || !fs.existsSync(file)) return response.writeHead(404).end()
        response.writeHead(200, { 'content-type': types[path.extname(file)] ?? 'application/octet-stream' })
        response.end(fs.readFileSync(file))
      })
      const late = setTimeout(() => { server.close(); server.closeAllConnections(); reject(new Error('the browser took too long')) }, 120_000)
      server.listen(0, '127.0.0.1', () => {
        child = spawn(program, argsFor(profile, `http://127.0.0.1:${server.address().port}/`), { stdio: 'ignore', detached: true })
        child.on('error', reject)
      })
    })
  } finally {
    // with all that it has started
    if (child?.pid) {
      try { process.kill(-child.pid, 'SIGKILL') } catch { /* it is gone */ }
      await new Promise((resolve) => child.exitCode === null && child.signalCode === null ? child.on('exit', resolve) : resolve())
    }
    fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5 })
  }
}

const PLACES = {
  node: (program) => output(program ?? process.execPath, ['file.mjs']),
  bun: (program) => output(program ?? 'bun', ['file.mjs']),
  deno: (program) => output(program ?? 'deno', ['run', '--allow-read', '--no-lock', 'file.mjs']),
  workerd: (program) => workerd(program ?? 'workerd'),
  chromium: (program) => browser(program ?? 'chromium', (profile, url) => ['--headless', '--no-first-run', '--disable-gpu', '--no-sandbox', `--user-data-dir=${profile}`, url]),
  firefox: (program) => browser(program ?? 'firefox', (profile, url) => ['--headless', '--no-remote', '--profile', profile, url])
}

let failed = 0
{
  // the same warnings from a computer with nothing else to do and from a busy one, and then with one that is missing or another
  const said = (...texts) => JSON.stringify(settled(texts.map((text) => ['a.pdf', false, 'note', text])))
  const all = 'pages 1-40: 40 invisible characters were left out'
  const idle = said('read by scanning', 'pages 39-40: 2 invisible characters were left out', all)
  const right = idle === said('read by scanning', 'page 40: 1 invisible character was left out', all) && idle === said('read by scanning', all) &&
    ![said('read by scanning', 'page 40: 1 invisible character was left out'), said(all), said('read by scanning', 'page 41: 1 invisible character was left out', all), said('read by scanning', 'page 40: 1 letter was left out', all),
      said('read by scanning', 'pages 1-39: 39 invisible characters were left out')].includes(idle)
  if (!right) { failed++; console.log(`FAIL what is said of pages, busy or not: ${idle}`) }
}
{
  // in the thread of a page Chromium makes no instance of a module of more than 8 MB at once, only by and by
  const { Instance } = WebAssembly
  WebAssembly.Instance = function () { throw new RangeError('WebAssembly.Instance is disallowed on the main thread, if the buffer size is larger than 8MB') }
  // the first calls, all at once, make one module; one that could not be had is asked for again
  const { default: make } = await import('../wasm/core.mjs')
  let compiled = 0
  const compile = async () => {
    if (++compiled === 1) throw new Error('no network')
    return await WebAssembly.compile(fs.readFileSync(path.join(wasm, 'pdfblood.wasm')))
  }
  const lib = make({ pages: 100, most: 1 << 30, compile })
  const invoice = own['A3-invoice.pdf']
  const first = await lib.open(invoice).then(() => 'no error', (error) => `${error.code}: ${error.message}`)
  const counts = await Promise.all(Array.from({ length: 9 }, async () => (await lib.open(invoice)).pageCount))
  const names = (one) => Object.keys(one).filter((name) => name !== 'default' && name !== 'module.exports').sort().join()
  const same = names(lib) === names(await import('../lib/index.mjs')) && names(lib) === names(await import('../wasm/node.mjs'))
  // a place that has no memory to give
  const { Memory } = WebAssembly
  WebAssembly.Memory = function () { throw new RangeError('could not allocate memory') }
  const none = await make({ pages: 100, most: 1 << 30, compile }).open(invoice).then(() => null, (error) => error)
  WebAssembly.Memory = Memory
  // one that has some again after a moment, as a browser that has not yet taken back what was let go
  let asked = 0
  WebAssembly.Memory = function (o) { if (++asked < 3) throw new RangeError('could not allocate memory'); return new Memory(o) }
  const later = await make({ pages: 100, most: 1 << 30, compile }).open(invoice).then((pdf) => pdf.pageCount, (error) => error.code)
  // however many calls fail, they do not take new memory each time, for a browser has room for some hundred only
  let memories = 0
  WebAssembly.Memory = function (o) { memories++; return new Memory(o) }
  const steady = make({ pages: 100, most: 1 << 30, compile })
  const deep = '<span style="display:inline-block">'.repeat(1000)
  for (let i = 0; i < 20; i++) {
    const ended = await steady.fromHtml(deep, { fonts: [], onWarning () {} }).then(() => 'no error', (error) => error.code)
    if (ended !== 'limit_exceeded' || (await steady.open(invoice)).pageCount !== 1) memories = NaN
  }
  // papers of two people can follow each other: when a call has ended, nothing of the first is left in any memory, also when it ended badly
  const seen = []
  WebAssembly.Memory = function (o) { const memory = new Memory(o); seen.push(memory); return memory }
  const clean = make({ pages: 100, most: 1 << 30, compile })
  const names_ = ['Quillon Vexmoor', 'Cable', 'geheim']
  const stays = []
  const look = (when) => {
    for (const memory of seen) for (const word of names_) for (const form of ['latin1', 'utf16le']) if (Buffer.from(memory.buffer).includes(Buffer.from(word, form))) stays.push(`${word} after ${when}`)
  }
  const paper = await clean.fromHtml('<p>Quillon Vexmoor owes 17', { fonts: [], onWarning () {} })
  const quiet = { onWarning () {} }
  // that this test sees what stays: one call that is none of these
  await (await clean.open(paper)).extractMarkdown()
  look('a call that keeps its memory')
  const noticed = stays.splice(0).length > 0
  await clean.redact(paper, { texts: ['Quillon Vexmoor'], ...quiet })
  look('redact')
  await clean.pii(invoice, { texts: ['Cable'], show: true, ...quiet })
  look('pii')
  await clean.redact(paper, { texts: ['Quillon Vexmoor'], mark: 'no word at all', ...quiet }).catch(() => {})
  look('a refusal')
  await clean.redact(paper.subarray(0, 300), { texts: ['Quillon Vexmoor'], ...quiet }).catch(() => {})
  look('a file that is cut')
  await clean.open(paper, { password: 'geheim' }).then((pdf) => pdf.extractMarkdown(), () => {})
  look('a password')
  await clean.open(paper).then((pdf) => pdf.extractMarkdown())
  await clean.fromHtml(deep, { fonts: [], ...quiet }).catch(() => {})
  look('a fault')
  WebAssembly.Memory = Memory
  // a place where all together may take 120 MB: with a file of 20 there are 80 left for the module, which one of 15 pages does not need
  const sizes = []
  WebAssembly.Memory = function (o) { sizes.push(o.maximum * 65536); return new Memory(o) }
  const small = make({ pages: 100, most: 100 << 20, whole: 120 << 20, compile })
  const padded = (size) => { const data = new Uint8Array(size).fill(32); data.set(invoice, 0); return data }
  const held = []
  for (const size of [invoice.length, 20 << 20, 45 << 20]) held.push(await small.open(padded(size), { onWarning () {} }).then((pdf) => pdf.pageCount, (error) => error.code))
  WebAssembly.Memory = Memory
  const counted = held.join() === '1,1,limit_exceeded' && sizes[0] === 100 << 20 && sizes.at(-1) === 80 << 20
  WebAssembly.Instance = Instance
  for (const [what, right] of Object.entries({ 'the files count too': counted, 'the names of the library': same, 'a module that cannot be had': first === 'missing_program: pdfblood.wasm cannot be loaded: no network', 'one module for all': compiled === 7 && counts.every((n) => n === 1), 'no memory at all': none?.code === 'limit_exceeded', 'memory after a while': later === 1, 'one memory for many calls that fail': memories === 1, 'nothing of a paper stays in the memory': noticed && stays.length === 0 && seen.length === 1 })) {
    if (!right) { failed++; console.log(`FAIL ${what}: ${first}, ${compiled}, ${counts}, ${none}, ${later}, ${memories}, ${stays}, ${noticed}, ${seen.length}, ${held}, ${sizes}`) }
  }
}
{
  // Every command that the program has, asked of the module itself: it does what the program does, or it refuses and gives nothing. A
  // command that is new in the program is refused until the list in src/wasm.blood has it, and then it belongs into RUNS.
  const RUNS = 'read text words tables chars markdown links inspect info images attachments merge split rotate pages form compress pii redact tag from-html'.split(' ')
  const OPTIONS = { merge: ['-o', '/out/b.pdf'], split: ['-o', '/out'], images: ['-o', '/out'], attachments: ['-o', '/out'], rotate: ['--by', '90', '-o', '/out/b.pdf'], pages: ['--keep', '1', '-o', '/out/b.pdf'], compress: ['-o', '/out/b.pdf'], redact: ['--text', 'Invoice', '-o', '/out/b.pdf'], tag: ['-o', '/out/b.pdf'], 'from-html': ['-o', '/out/b.pdf'] }
  const refused = { encrypt: ['-o', '/out/b.pdf'], decrypt: ['-o', '/out/b.pdf'] }
  const script = execFileSync(process.env.PDFBLOOD_BINARY, ['completions', 'bash'], { encoding: 'utf8' })
  const commands = /words='(read [^']*)'/.exec(script)?.[1].split(' ') ?? []
  const module = await WebAssembly.compile(fs.readFileSync(path.join(wasm, 'pdfblood.wasm')))
  const text = (bytes) => Buffer.from(bytes).toString()
  const ask = (args, name, data) => {
    const memory = new WebAssembly.Memory({ initial: 200, maximum: 16384 })
    // the file stays here, and what is written comes here
    const given = new Map()
    const made = new Map()
    const whole = (file) => given.get(file) ?? (made.has(file) ? Buffer.concat(made.get(file)) : undefined)
    const engine = new WebAssembly.Instance(module, { env: {
      memory,
      pdfblood_host_given: (index, file) => { given.set(file >>> 0, Buffer.from(data)) },
      pdfblood_host_size: (file) => whole(file >>> 0)?.length ?? -1,
      pdfblood_host_read: (file, at, into, n) => { new Uint8Array(memory.buffer).set(whole(file >>> 0).subarray(at, at + n), into) },
      pdfblood_host_write: (file, from, n) => { made.set(file >>> 0, [...made.get(file >>> 0) ?? [], Buffer.from(new Uint8Array(memory.buffer, from, n))]) }
    } }).exports
    engine.__wasm_call_ctors?.()
    const number = (n) => { const four = Buffer.alloc(4); four.writeUInt32LE(n); return four }
    const part = (bytes) => { const all = Buffer.from(bytes); return Buffer.concat([number(all.length), all]) }
    const request = Buffer.concat([number(args.length), ...args.map(part), part(''), number(1), part(name)])
    const start = engine.blood_alloc(request.length, 16) >>> 0
    new Uint8Array(memory.buffer).set(request, start)
    const held = engine.pdfblood_run(start, request.length)
    const size = engine.pdfblood_size(held) >>> 0
    const room = engine.blood_alloc(size, 16) >>> 0
    if (room === 0 || engine.pdfblood_take(held, room, size) === 0) throw new Error('the module gives no answer')
    const answer = Buffer.from(memory.buffer, room, size)
    let from = 0
    const next = () => { const n = answer.readUInt32LE(from); from += 4 + n; return answer.subarray(from - n, from) }
    const [status, said] = [next()[0], text(next())]
    const names = []
    while (from < answer.length) { names.push(text(next())); from += 4 }
    return { status, out: text(whole(0xfffffffd) ?? ''), said, made: names.length }
  }
  const wrong = []
  if (commands.length < RUNS.length + 2 || !Object.keys(refused).every((c) => commands.includes(c))) wrong.push(`the commands of the program are ${commands}`)
  for (const command of new Set([...commands, 'a-new-one', ''])) {
    const html = command === 'from-html'
    const got = ask([command, html ? '/in/a.html' : '/in/a.pdf', ...(OPTIONS[command] ?? refused[command] ?? [])], html ? '/in/a.html' : '/in/a.pdf', html ? '<p>x' : files['A3-invoice.pdf'])
    // a page without a title or a language leaves something open: 6
    if (RUNS.includes(command) ? got.status !== (command === 'tag' ? 6 : 0) : got.status === 0 || got.out !== '' || got.made !== 0 || !got.said.includes(`${command} is not part of the WebAssembly version`)) wrong.push(`${command}: status ${got.status}, ${got.made} files, ${got.said}`)
  }
  const option = ask(['rotate', '/in/a.pdf', '--by', '90', '--new-one', '-o', '/out/b.pdf'], '/in/a.pdf', files['A3-invoice.pdf'])
  if (option.status === 0 || option.made !== 0 || !option.said.includes('--new-one of rotate is not part')) wrong.push(`an option that it does not know: ${option.status}, ${option.said}`)
  for (const one of wrong) console.log(`FAIL a command of the module: ${one}`)
  if (wrong.length === 0) console.log(`ok   commands: ${RUNS.length} run, the ${commands.length - RUNS.length} others are refused`)
  failed += wrong.length
}
try {
  for (const one of process.argv.length > 2 ? process.argv.slice(2) : ['node']) {
    const [place, program] = one.split(/=(.*)/s)
    let result
    try {
      result = JSON.parse(await PLACES[place](program))
    } catch (error) {
      result = { got: {}, problems: [String(error)] }
    }
    const { got, problems, took } = result
    for (const [name, text] of Object.entries(want)) {
      if (got[name] === text) continue
      let i = 0
      while (got[name] !== undefined && got[name][i] === text[i]) i++
      problems.push(`${name}: ${got[name]?.slice(Math.max(0, i - 60), i + 100)}\n     not ${text.slice(Math.max(0, i - 60), i + 100)}`)
    }
    for (const problem of problems) console.log(`FAIL ${place}: ${problem}`)
    failed += problems.length
    console.log(`${problems.length === 0 ? 'ok  ' : 'FAIL'} ${place}: ${Object.keys(want).length} groups of calls on ${Object.keys(files).length} files, ${problems.length} problems, ${took} ms`)
  }
} finally {
  fs.rmSync(work, { recursive: true, force: true })
}
process.exit(failed ? 1 : 0)
