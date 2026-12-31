// Compares what the library gives with what the command prints and with what the Python package gives, on the PDFs of some folders.
//
//   PDFBLOOD_BINARY=./pdfblood node npm/tests/compare.mjs [--part 1/4] [--files 300] [--python PYTHON] [--types FOLDER] [--wasm] [--only-personal] FOLDER...
//
// Of more than `--files` PDFs so many are taken, by the digest of their names. Everything that the library can give is asked for:
// page by page and all at once, from a path and from bytes. The Python package is taken from python/, with the PYTHON named.
// `--wasm` asks the module for WebAssembly for personal data and what is made without it, too; `--only-personal` leaves the rest out.
// `--types` writes what came out into FOLDER as TypeScript, with its types; `tsc` then says whether the types are exact.
import assert from 'node:assert/strict'
import { spawn, spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import readline from 'node:readline'
import { fileURLToPath } from 'node:url'
import { parseArgs } from 'node:util'
import * as pdfblood from '../lib/index.mjs'

const { values: args, positionals: folders } = parseArgs({
  allowPositionals: true,
  options: { part: { type: 'string', default: '1/1' }, files: { type: 'string', default: '1000000' }, python: { type: 'string' }, types: { type: 'string' }, wasm: { type: 'boolean' }, 'only-personal': { type: 'boolean' } }
})
const here = path.dirname(fileURLToPath(import.meta.url))
const digest = (data) => typeof data === 'string' ? data : createHash('sha256').update(data).digest('hex')

const all = []
for (const folder of folders) {
  for (const name of fs.readdirSync(folder, { recursive: true })) {
    const file = path.join(folder, name)
    if (/\.pdf$/i.test(name) && fs.statSync(file).isFile()) all.push([digest(`${path.basename(folder)}/${name}`), file])
  }
}
const [part, parts] = args.part.split('/').map(Number)
const files = all.sort(([a], [b]) => a < b ? -1 : 1).slice(0, Number(args.files)).map(([, file]) => file).filter((_, i) => i % parts === part - 1)

const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'pdfblood-compare-'))
const env = { ...process.env }
delete env.PDFBLOOD_PASSWORD

function command (...words) {
  const run = spawnSync(pdfblood.findProgram(), words, { env, maxBuffer: 1 << 30 })
  return { out: run.stdout, status: run.status }
}

/** The names of the program and of Python. */
function snake (value) {
  if (Array.isArray(value)) return value.map(snake)
  if (value === null || typeof value !== 'object') return value
  return Object.fromEntries(Object.entries(value).map(([k, v]) => [k.replace(/[A-Z]/g, (c) => `_${c.toLowerCase()}`), snake(v)]))
}

async function get (call) {
  try {
    return await call()
  } catch (error) {
    if (error instanceof pdfblood.PdfbloodError) return `${error.name} ${error.code}`
    throw error
  }
}

const quiet = { onWarning () {} }
const seen = { Info: [], Inspection: [], PageInspection: [], Form: [], ImageFile: [], ImageData: [], PartFile: [], PartData: [], Word: [], Char: [], Link: [], Links: [], PersonalData: [], Redaction: [] }

const inside = args.wasm ? await import('../wasm/node.mjs') : null

/** What to look for in a file: one of its own words, always the same one, and one that no file has. */
function wordsOf (file) {
  const words = [...new Set(command('text', '--pages', '1', '--', file).out.toString().match(/\p{L}{5,}/gu) ?? [])].sort((a, b) => digest(Buffer.from(a)) < digest(Buffer.from(b)) ? -1 : 1)
  return [...words.slice(0, 1), 'Nobody Atall']
}

/** Personal data, and files without it: what the library gives, and what the command prints. */
async function personal (file) {
  const texts = wordsOf(file)
  const list = path.join(scratch, 'texts.txt')
  fs.writeFileSync(list, texts.join('\n') + '\n')
  const wrong = []
  // The library says once what the command says again. The words are those of each language; the numbers and places in them are the same, and so is whether something is missing
  const told = (messages) => messages.map((m) => `${m.partial} ${m.text.match(/\d+/g)}`).join('\n')
  const lines = (errors) => [...new Set(errors.toString().split('\n').filter((line) => line.startsWith('pdfblood: ')))].map((line) => `${line.startsWith('pdfblood: error')} ${line.match(/\d+/g)}`).join('\n')
  const search = [[{ sure: 'low', show: true }, ['--sure', 'low', '--show']], [{ texts, profile: 'hipaa' }, ['--text-file', list, '--no-heading', '--profile', 'hipaa']]]
  const remove = [[{ texts, mark: 'label' }, ['--text-file', list, '--no-heading', '--mark', 'label']], [{ profile: 'all', sure: 'low' }, ['--profile', 'all', '--sure', 'low']]]
  for (const [name, lib] of Object.entries({ library: pdfblood, module: inside })) {
    if (lib === null) continue
    const source = name === 'module' ? fs.readFileSync(file) : file
    const run = async (call) => {
      const messages = []
      const value = await call({ onWarning: (m) => messages.push(m) }).catch((error) => { if (!(error instanceof lib.PdfbloodError)) throw error; return error })
      return { value, messages }
    }
    const check = (what, { value, messages }, { status, stdout, stderr }, same) => {
      const fine = status === 0 || status === 6
      if (value instanceof lib.PdfbloodError) {
        // The module has less memory and a smaller stack than the program
        if (fine && !(name === 'module' && value.code === 'limit_exceeded')) wrong.push(`${name}: ${what}: ${value.message}`)
        if (!fine && !stderr.toString().includes(`[${value.code}]`)) wrong.push(`${name}: ${what}: ${value.code}, and the command says ${stderr}`)
      } else if (!fine || !same(value, stdout, status)) wrong.push(`${name}: ${what} differs from the command`)
      else if (told(messages) !== lines(stderr)) wrong.push(`${name}: ${what} says something else: ${told(messages)}`)
    }
    for (const [options, words] of search) {
      const want = spawnSync(pdfblood.findProgram(), ['pii', file, ...words, '--json'], { env, maxBuffer: 1 << 30 })
      const got = await run((more) => lib.pii(source, { ...options, ...more }))
      if (got.messages.some((m) => / --[a-z]/.test(m.text.replace(/"[^"]*"/g, '')))) wrong.push(`${name}: ${got.messages.map((m) => m.text)}`)
      check(`pii ${words}`, got, want, (value, out) => {
        seen.PersonalData.push(value)
        const { input, ...printed } = JSON.parse(out)
        assert.deepStrictEqual(snake(value), printed)
        return true
      })
    }
    for (const [options, words] of remove) {
      const want = spawnSync(pdfblood.findProgram(), ['redact', file, ...words, '-o', '-'], { env, maxBuffer: 1 << 30 })
      const got = await run((more) => lib.redact(source, { ...options, ...more, draft: true }))
      if (got.messages.some((m) => / --[a-z]/.test(m.text.replace(/"[^"]*"/g, '')))) wrong.push(`${name}: ${got.messages.map((m) => m.text)}`)
      check(`redact ${words}`, got, want, ({ data, draft, ...value }, out, status) => {
        const { bytes, ...told } = value
        seen.Redaction.push(told)
        if (bytes !== out.length) return false
        return value.needsReview === (status === 6) && (data === undefined) === value.needsReview && value.look.some((one) => one.kind === 'error') === value.needsReview && out.equals(data ?? draft)
      })
    }
  }
  return wrong
}

async function report (file) {
  const pdf = await get(() => pdfblood.open(file, quiet))
  if (typeof pdf === 'string') return { open: pdf }
  const pages = []
  for await (const page of pdf) {
    const size = await get(() => page.size())
    const inspect = await get(() => page.inspect())
    if (typeof inspect !== 'string') seen.PageInspection.push(inspect)
    pages.push({
      text: await get(() => page.extractText()),
      words: await get(() => page.extractWords()),
      tables: await get(() => page.extractTables()),
      continues: await get(() => page.continuesPage()),
      markdown: await get(() => page.extractMarkdown()),
      size: typeof size === 'string' ? size : [size.width, size.height, size.rotation],
      inspect: snake(inspect)
    })
  }
  // By themselves: a message names the pages of one run, and with more kinds of results side by side than programs are kept, the runs
  // of the two libraries do not begin at the same pages.
  for await (const page of pdf) {
    const links = await get(() => page.links())
    if (typeof links !== 'string') seen.Link.push(...links)
    pages[page.pageNumber - 1].links = snake(links)
  }
  const info = await get(() => pdf.info())
  const inspect = await get(() => pdf.inspect())
  const links = await get(() => pdf.links())
  if (typeof links !== 'string') seen.Links.push(links)
  const found = { count: pdf.pageCount, encrypted: pdf.encrypted, pages, info: snake(info), inspect: snake(inspect), links: snake(links), markdown: await get(() => pdf.extractMarkdown()) }
  found.messages = pdf.messages.map((m) => [m.partial, m.code, m.text]).sort((a, b) => a[2] < b[2] ? -1 : 1)
  await pdf.close()
  const [rotate, select, merge, flat, form, images, split] = await Promise.all([
    get(() => pdfblood.rotate(file, 90, quiet)),
    get(() => pdfblood.selectPages(fs.readFileSync(file), { keep: 1, ...quiet })),
    get(() => pdfblood.merge([file, { source: file, pages: 1 }], quiet)),
    get(() => pdfblood.fillForm(file, null, { flatten: true, ...quiet })),
    get(() => pdfblood.readForm(file, quiet)),
    get(() => pdfblood.extractImages(file, quiet)),
    get(() => pdfblood.split(file, { every: 5, ...quiet }))
  ])
  if (typeof info !== 'string') seen.Info.push(info)
  if (typeof inspect !== 'string') seen.Inspection.push(inspect)
  if (typeof form !== 'string') seen.Form.push(form)
  const held = (list) => typeof list === 'string' ? list : list.map(({ data, ...one }) => ({ ...snake(one), data: data && digest(data) }))
  if (typeof images !== 'string') seen.ImageFile.push(...images.map(({ data, ...one }) => ({ ...one, path: data && 'a.png' })))
  if (typeof split !== 'string') seen.PartFile.push(...split.map(({ data, ...one }) => ({ ...one, path: 'a.pdf' })))
  return { ...found, rotate: digest(rotate), select: digest(select), merge: digest(merge), flat: digest(flat), form: snake(form), images: held(images), split: held(split) }
}

/** The same report, by the command alone. */
function printed (file) {
  const read = (what) => {
    const { out, status } = command(what, '--json', '--', file)
    return { value: out.length > 0 ? JSON.parse(out) : null, status }
  }
  const [text, words, tables, markdown, links, info, inspect] = ['text', 'words', 'tables', 'markdown', 'links', 'info', 'inspect'].map(read)
  if (text.value === null) return null
  const of = (one, key) => key in one ? one[key] : `PdfbloodError ${one.error.code}`
  const whole = ({ value, status }) => status === 0 || status === 6 ? value : null
  const made = (...words) => {
    const { out, status } = command(...words)
    return (status === 0 || status === 6) && out.length > 0 ? digest(out) : null
  }
  const folder = fs.mkdtempSync(path.join(scratch, 'x'))
  const several = (list, key, ...words) => {
    const { out, status } = command(...words, '-o', folder, '--json')
    if ((status !== 0 && status !== 6) || out.length === 0) return null
    return JSON.parse(out)[list].map(({ [key]: name, ...one }) => ({ ...one, data: name && digest(fs.readFileSync(name)) }))
  }
  const form = command('form', file, '--json')
  const result = {
    count: info.value.page_count,
    encrypted: info.value.encrypted,
    pages: text.value.pages.map((one, i) => ({
      text: of(one, 'text'),
      words: of(words.value.pages[i], 'words'),
      tables: of(tables.value.pages[i], 'tables'),
      // nobody knows when the tables cannot be read
      continues: 'tables' in tables.value.pages[i] ? tables.value.pages[i].continues_page ?? null : of(tables.value.pages[i], 'tables'),
      markdown: of(markdown.value.pages[i], 'markdown'),
      links: of(links.value.pages[i], 'links'),
      size: 'width' in info.value.pages[i] ? [info.value.pages[i].width, info.value.pages[i].height, info.value.pages[i].rotation] : `PdfbloodError ${info.value.pages[i].error.code}`,
      inspect: 'width' in inspect.value.pages[i] ? inspect.value.pages[i] : `PdfbloodError ${inspect.value.pages[i].error.code}`
    })),
    info: whole(info),
    inspect: whole(inspect),
    links: whole(links),
    markdown: command('markdown', '--', file).out.toString(),
    rotate: made('rotate', file, '--by', '90', '-o', '-'),
    select: made('pages', file, '--keep', '1', '-o', '-'),
    merge: made('merge', file, file, '--pages', '1', '-o', '-'),
    flat: made('form', file, '--flatten', '-o', '-'),
    form: (form.status === 0 || form.status === 6) && form.out.length > 0 ? JSON.parse(form.out) : null,
    images: several('images', 'path', 'images', file),
    split: several('files', 'output', 'split', file, '--every', '5')
  }
  fs.rmSync(folder, { recursive: true })
  return result
}

/** Where two reports differ; null is a refusal, for which the library gives a name of an error. */
function differences (got, want) {
  const wrong = []
  for (const [key, value] of Object.entries(want)) {
    if (key === 'pages' && got.pages?.length === value.length) {
      value.forEach((page, i) => wrong.push(...differences(got.pages[i], page).map((name) => `page ${i + 1}: ${name}`)))
      continue
    }
    if (value === null && key !== 'continues') {
      if (typeof got[key] !== 'string' || !/^\w+Error \w+$/.test(got[key])) wrong.push(key)
      continue
    }
    try {
      assert.deepStrictEqual(got[key], value)
    } catch {
      wrong.push(key)
    }
  }
  return wrong
}

const python = args.python === undefined ? null : spawn(args.python, [path.join(here, 'compare.py')], { stdio: ['pipe', 'pipe', 'inherit'], env: { ...env, PYTHONPATH: path.join(here, '..', '..', 'python') } })
const lines = python && readline.createInterface({ input: python.stdout, crlfDelay: Infinity })[Symbol.asyncIterator]()

let bad = 0
let opened = 0
let pages = 0
for (const file of files) {
  if (args['only-personal']) {
    const wrong = await personal(file)
    if (wrong.length > 0) {
      bad++
      console.log(`${file}: ${wrong.slice(0, 5).join('; ')}`)
    }
    continue
  }
  python?.stdin.write(JSON.stringify(file) + '\n')
  const got = await report(file)
  const want = printed(file)
  const wrong = []
  if (got.open) {
    if (want !== null) wrong.push(`open: ${got.open}`)
  } else {
    opened++
    pages += got.pages.length
    if (want === null) wrong.push('the command does not open it')
    else wrong.push(...differences(got, want).map((name) => `${name} differs from the command`))
  }
  wrong.push(...await personal(file))
  if (lines) {
    const other = JSON.parse((await lines.next()).value)
    other.messages?.sort((a, b) => a[2] < b[2] ? -1 : 1)
    // the words of a few messages are those of each language
    const plain = (list) => list?.map(([partial, code, text]) => [partial, code, text.replace(/overwrite[=:] ?[Tt]rue|[a-zA-Z_-]*(max_memory|maxMemory)/g, '')])
    wrong.push(...differences({ ...got, messages: plain(got.messages) }, { ...other, messages: plain(other.messages) }).map((name) => `${name} differs from Python`))
  }
  if (wrong.length > 0) {
    bad++
    console.log(`${file}: ${wrong.slice(0, 5).join('; ')}${wrong.length > 5 ? `; and ${wrong.length - 5} more` : ''}`)
  }
}
python?.stdin.end()
fs.rmSync(scratch, { recursive: true, force: true })

if (args.types !== undefined) {
  fs.mkdirSync(args.types, { recursive: true })
  const module = JSON.stringify(path.relative(args.types, path.join(here, '..', 'lib', 'index.js')))
  const text = Object.entries(seen).filter(([, list]) => list.length > 0).map(([name, list]) => {
    // each shape once: with thousands of equal ones the check takes minutes
    const shapes = new Map()
    const shape = (value) => Array.isArray(value) ? `[${[...new Set(value.map(shape))].sort()}]` : value !== null && typeof value === 'object' ? `{${Object.entries(value).map(([k, v]) => `${k}:${shape(v)}`)}}` : typeof value === 'string' && value.length < 20 && /^[a-z_0-9]+$/.test(value) ? value : value === null ? 'null' : typeof value
    // text at places that are no numbers, which only broken files have, has boxes of nulls: the types do not trouble everybody with that
    const cut = (value) => Array.isArray(value) && value.length === 4 && value.every((v) => v === null) ? [0, 0, 0, 0] : Array.isArray(value) && value.every((v) => typeof v === 'number') ? value : Array.isArray(value) ? [...new Map(value.map((v) => [shape(v), v])).values()].map(cut) : value !== null && typeof value === 'object' ? Object.fromEntries(Object.entries(value).map(([k, v]) => [k, ['box', 'dpi', 'areas'].includes(k) ? v : cut(v)])) : value
    for (const value of list) shapes.set(shape(value), cut(value))
    return `export const all${name}: ${name === 'Redaction' ? '(p.Redacted | p.RedactedDraft)' : `p.${name}`}[] = ${JSON.stringify([...shapes.values()], null, 1)}\n`
  })
  fs.writeFileSync(path.join(args.types, `part${part}.ts`), `import type * as p from ${module}\n${text.join('')}`)
}
console.log(`${files.length} files, ${opened} of them opened, ${pages} pages; ${bad} files differ`)
process.exitCode = bad > 0 ? 1 : 0
