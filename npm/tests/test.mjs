// Tests of the library. No test framework and no packages, so that they run everywhere the library does:
//
//   PDFBLOOD_BINARY=./pdfblood node npm/tests/test.mjs [--part 1/4] [WORDS]     also with bun, and with deno run -A
//
// Without PDFBLOOD_BINARY, and with PDFBLOOD_MODULE=pdfblood, they test the installed package. WORDS chooses tests by name.
import assert from 'node:assert/strict'
import childProcess, { execFileSync, spawn, spawnSync } from 'node:child_process'
import fs from 'node:fs'
import { createRequire } from 'node:module'
import os from 'node:os'
import path from 'node:path'
import process from 'node:process'
import { setTimeout as sleep } from 'node:timers/promises'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { inspect } from 'node:util'
import zlib from 'node:zlib'
import { form, line, links, manyPages, tooManyRules } from './files.mjs'

const here = path.dirname(fileURLToPath(import.meta.url))
const MODULE = process.env.PDFBLOOD_MODULE ?? pathToFileURL(path.join(here, '..', 'lib', 'index.mjs')).href
const pdfblood = await import(MODULE)
const { open, PdfbloodError, PasswordError, UsageError, OutputExistsError, PartialError } = pdfblood

const CASES = process.env.PDFBLOOD_CASES ?? path.join(here, '..', '..', 'tests', 'cases')
const WINDOWS = process.platform === 'win32'
const LINUX = process.platform === 'linux'
const one = (name) => path.join(CASES, name)

const tests = []
const test = (name, work, skip = false) => tests.push({ name, work, skip })

let folder

/** What the command prints. */
function command (args, env = {}) {
  const run = spawnSync(pdfblood.findProgram(), args, { env: { ...process.env, ...env }, maxBuffer: 1 << 30, cwd: folder })
  return run.stdout
}
const json = (...args) => JSON.parse(command(args).toString())

/** The arguments of the programs that are started while `work` runs. */
async function started (work) {
  const real = childProcess.spawn
  const seen = []
  childProcess.spawn = (program, args, options) => {
    seen.push(args)
    return real(program, args, options)
  }
  try {
    await work()
  } finally {
    childProcess.spawn = real
  }
  return seen
}

/** The warnings of the process while `work` runs. */
async function warned (work) {
  const seen = []
  const real = process.emitWarning
  process.emitWarning = (text, options) => seen.push({ text, ...options })
  try {
    await work()
  } finally {
    process.emitWarning = real
  }
  return seen
}

const quiet = { onWarning () {} }
const camel = (value) => {
  if (Array.isArray(value)) return value.map(camel)
  if (value === null || typeof value !== 'object') return value
  return Object.fromEntries(Object.entries(value).map(([k, v]) => [k.replace(/_(.)/g, (_, c) => c.toUpperCase()), camel(v)]))
}

async function texts (source) {
  const out = []
  for await (const page of await open(source, quiet)) out.push(await page.extractText())
  return out
}

// what we start has this too, and what another test run beside this one starts has not
process.env.PDFBLOOD_TEST = `run ${process.pid}`

/** The programs of ours that run. */
function left () {
  if (!LINUX) return 0
  const own = fs.realpathSync(pdfblood.findProgram())
  let count = 0
  for (const pid of fs.readdirSync('/proc').filter((name) => /^\d+$/.test(name))) {
    try {
      if (fs.readlinkSync(`/proc/${pid}/exe`) === own && !fs.readFileSync(`/proc/${pid}/status`, 'utf8').includes('State:\tZ') &&
        fs.readFileSync(`/proc/${pid}/environ`, 'utf8').split('\0').includes(`PDFBLOOD_TEST=${process.env.PDFBLOOD_TEST}`)) count++
    } catch { /* gone, or somebody else's */ }
  }
  return count
}

// the same moments in every run (mulberry32)
let seed = 1
function chance () {
  seed = seed + 0x6D2B79F5 | 0
  let t = Math.imul(seed ^ seed >>> 15, 1 | seed)
  t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t
  return ((t ^ t >>> 14) >>> 0) / 4294967296
}

async function nothingLeft (before, patience = 20_000) {
  for (const end = Date.now() + patience; Date.now() < end; await sleep(20)) if (left() <= before) return
  assert.fail('a program is still running')
}

// ---- What comes out ----

test('the same as the command', async () => {
  for (const name of ['A1-statement.pdf', 'A3-invoice.pdf', 'A8-two-pages.pdf', 'M1-two-columns.pdf']) {
    const pdf = await open(one(name))
    for (const [what, get] of [
      ['text', (p) => p.extractText()], ['words', (p) => p.extractWords()], ['tables', (p) => p.extractTables()],
      ['markdown', (p) => p.extractMarkdown()], ['chars', (p) => p.extractChars()]
    ]) {
      const want = json(what, '--json', one(name)).pages.map((p) => p[what])
      const got = []
      for (const page of pdf.pages) got.push(await get(page))
      assert.deepEqual(got, want, what)
      // and asked for all at once
      assert.deepEqual(await Promise.all(pdf.pages.map(get)), want, what)
    }
    assert.deepEqual(await pdf.info(), camel(json('info', '--json', one(name))))
    assert.deepEqual(await pdf.inspect(), camel(json('inspect', '--json', one(name))))
    assert.deepEqual(await Promise.all(pdf.pages.map((p) => p.inspect())), (await pdf.inspect()).pages)
    assert.deepEqual(await pdf.pages[0].inspect({ look: true }), camel(json('inspect', '--look', '--json', one(name))).pages[0])
    assert.equal(await pdf.extractMarkdown(), command(['markdown', one(name)]).toString())
    await pdf.close()
  }
})

test('settings', async () => {
  const name = one('A3-invoice.pdf')
  await using_(open(name), async (pdf) => {
    const page = pdf.page(1)
    assert.equal(await page.extractText({ layout: true }) + '\n', command(['text', '--layout', name]).toString())
    assert.equal(await page.extractText({ xTolerance: 30, layout: false }) + '\n', command(['text', '--set', 'x_tolerance=30', name]).toString())
    assert.deepEqual(await page.extractWords({ keepBlankChars: true, yTolerance: undefined }), json('words', '--json', '--set', 'keep_blank_chars=true', name).pages[0].words)
    const settings = { verticalStrategy: 'explicit', horizontalStrategy: 'text', explicitVerticalLines: [50, 200.5, 400] }
    const want = json('tables', '--json', '--set', 'vertical_strategy=explicit', '--set', 'horizontal_strategy=text', '--set', 'explicit_vertical_lines=50,200.5,400', name)
    assert.deepEqual(await page.extractTables(settings), want.pages[0].tables)
  })
})

/** `await using`, which the oldest versions do not know. */
async function using_ (opening, work) {
  const pdf = await opening
  try {
    return await work(pdf)
  } finally {
    await pdf[Symbol.asyncDispose ?? Symbol.for('nodejs.asyncDispose')]()
  }
}

test('crop', async () => {
  const name = one('A3-invoice.pdf')
  await using_(open(name), async (pdf) => {
    const { width, height, rotation } = await pdf.pages[0].size()
    const part = pdf.pages[0].crop([0, 0, width, height / 2])
    assert.deepEqual(await part.size(), { width, height: height / 2, rotation })
    assert.equal(await part.extractText() + '\n', command(['text', '--crop', `0,0,${width},${height / 2}`, name]).toString())
    await assert.rejects(pdf.pages[0].crop([0, 0, 9999, 9999]).extractText(), (error) => error instanceof UsageError && error.code === 'bad_crop' && error.page === 1)
  })
})

test('one table', async () => {
  await using_(open(one('A9-separate.pdf')), async (pdf) => {
    const tables = await pdf.pages[0].extractTables()
    assert(tables.length > 1)
    const cells = (table) => table.flat().filter((cell) => cell !== null).length
    const largest = await pdf.pages[0].extractTable()
    assert.equal(cells(largest), Math.max(...tables.map(cells)))
  })
  await using_(open(manyPages(1)), async (pdf) => assert.equal(await pdf.pages[0].extractTable(), null))
})

test('jobs', async () => {
  const name = path.join(folder, 'long.pdf')
  fs.writeFileSync(name, manyPages(40))
  const all = (options) => using_(open(name, options), async (pdf) => [await Promise.all(pdf.pages.map((page) => page.extractText())), await pdf.extractMarkdown(), await pdf.pages[0].extractWords()])
  const wanted = await all({})
  for (const jobs of [1, 3, 256, undefined]) assert.deepEqual(await all({ jobs }), wanted)
  for (const jobs of [0, -1, 257, 1.5, '2', NaN, null]) await assert.rejects(open(name, { jobs }), (error) => error instanceof UsageError && error.message === 'jobs takes a whole number from 1 to 256')
  const real = process.env.PDFBLOOD_BINARY
  if (WINDOWS || real === undefined) return
  // the commands that know nothing of it are not given it
  const [program, log] = [path.join(folder, 'told'), path.join(folder, 'told.log')]
  fs.writeFileSync(program, `#!/bin/sh\necho "$*" >> '${log}'\nexec '${path.resolve(real)}' "$@"\n`, { mode: 0o755 })
  await withProgram(program, async () => assert.deepEqual(await all({ jobs: 1 }), wanted))
  const told = fs.readFileSync(log, 'utf8').trim().split('\n')
  for (const command of ['text', 'markdown', 'words', 'info']) assert(told.some((line) => line.startsWith(`${command} `)), told.join())
  for (const line of told) assert.equal(line.includes(' --jobs 1 '), /^(text|markdown) /.test(line), line)
})

test('compat', async () => {
  const name = one('M1-two-columns.pdf')
  await using_(open(name, { compat: 'pdfplumber' }), async (pdf) => {
    assert.equal(await pdf.pages[0].extractText() + '\n', command(['text', '--compat', 'pdfplumber', '--pages', '1', name]).toString())
  })
})

test('results belong to the caller', async () => {
  await using_(open(one('A3-invoice.pdf')), async (pdf) => {
    const words = await pdf.pages[0].extractWords()
    const count = words.length
    words.length = 0
    assert.equal((await pdf.pages[0].extractWords()).length, count)
  })
  // memory of its own, not a part of what small buffers share
  const made = await pdfblood.rotate(manyPages(1), 90)
  assert.equal(made.buffer.byteLength, made.length)
  assert(Buffer.isBuffer(made))
})

test('links', async () => {
  const name = path.join(folder, 'links.pdf')
  fs.writeFileSync(name, links())
  const want = camel(json('links', '--json', name))
  await using_(open(name), async (pdf) => {
    const found = await pdf.page(1).links()
    assert.deepEqual(found.map(({ from, kind, target, text }) => [from, kind, target, text]), [
      ['link', 'web', 'https://example.com/a_b', 'report'], ['link', 'page', '#page=2', 'next'], ['link', 'page', null, 'dead'], ['link', 'program', 'setup.exe', '']
    ])
    assert.deepEqual([found[1].toPage, found[1].toX, found[1].toTop, found[2].toPage, found[3].over], [2, 10, 50, null, 'nothing'])
    assert.deepEqual(found, want.pages[0].links)
    assert.deepEqual(await pdf.page(2).links(), [])
    assert.deepEqual(await pdf.page(1).crop([0, 0, 200, 50]).links(), found.slice(0, 1))
    const all = await pdf.links()
    assert.deepEqual(all, want)
    assert.deepEqual(all.bookmarks.map(({ text, level, target }) => [text, level, target]), [['One', 1, '#page=2'], ['Below', 2, 'https://example.com/below']])
    const page = pdf.page(1)
    assert.match(await page.extractMarkdown(), /See the \[report\]\(https:\/\/example\.com\/a_b\)/)
    assert.ok(!(await page.extractMarkdown()).includes('#page=2'))
    assert.match(await page.extractMarkdown({ links: 'all', xTolerance: undefined }), /\[next\]\(#page=2\)/)
    assert.ok(!(await page.extractMarkdown({ links: 'none' })).includes(']('))
    assert.equal(await pdf.extractMarkdown({ links: 'all' }), command(['markdown', '--links', 'all', name]).toString())
    await assert.rejects(page.extractMarkdown({ links: 'some' }), (error) => error instanceof UsageError && error.message.startsWith('links takes'))
  })
  // the bookmarks belong to the whole file
  await using_(open(name, { pages: [2] }), async (pdf) => assert.deepEqual(await pdf.links(), { pages: [{ page: 2, links: [] }] }))
  assert.equal(await pdfblood.read(name, { links: 'none' }), command(['read', '--links', 'none', name]).toString())
  assert.notEqual(await pdfblood.read(name, { links: 'none' }), await pdfblood.read(name))
})

test('bold and italic', async () => {
  const [html, name] = [path.join(folder, 'bold.html'), path.join(folder, 'bold.pdf')]
  fs.writeFileSync(html, '<p>Here are <b>two bold</b> words and <i>some more</i> in a line of plain text that goes on.</p>')
  command(['from-html', html, '-o', name])
  await using_(open(name), async (pdf) => {
    assert.match(await pdf.page(1).extractMarkdown(), /\*\*two bold\*\* words and \*some more\* in/)
    assert.match(await pdf.page(1).extractMarkdown({ emphasis: false }), /two bold words and some more in/)
    assert.equal(await pdf.extractMarkdown({ emphasis: false }), command(['markdown', '--no-emphasis', name]).toString())
  })
  assert.equal(await pdfblood.read(name, { emphasis: false }), command(['read', '--no-emphasis', name]).toString())
})

test('read', async () => {
  const name = one('A8-two-pages.pdf')
  assert.equal(await pdfblood.read(name), command(['read', name]).toString())
  assert.equal(await pdfblood.read(name, { pages: 2, maxBytes: 2000 }), command(['read', name, '--pages', '2', '--max-bytes', '2000']).toString())
  assert.match(await pdfblood.read(manyPages(30), { find: 'page 17' }), /page 17 of the file/)
  await assert.rejects(pdfblood.read(name, { maxBytes: 5 }), (error) => error instanceof UsageError && error.message.startsWith('maxBytes takes a number'))
})

// ---- Ways to open ----

test('sources', async () => {
  const name = one('A8-two-pages.pdf')
  const want = json('text', '--json', name).pages.map((p) => p.text)
  const data = fs.readFileSync(name)
  const offset = new Uint8Array(data.length + 10)
  offset.set(data, 7)
  for (const source of [name, pathToFileURL(name), data, new Uint8Array(data), new Uint8Array(data).buffer, offset.subarray(7, 7 + data.length)]) assert.deepEqual(await texts(source), want)
  for (const wrong of [undefined, null, 5, {}, [], new URL('https://example.com/a.pdf')]) await assert.rejects(open(wrong), TypeError)
  await assert.rejects(open(''), UsageError)
})

test('a named pipe', async () => {
  const pipe = path.join(folder, 'pipe.pdf')
  execFileSync('mkfifo', [pipe])
  const writing = fs.promises.writeFile(pipe, manyPages(3))
  assert.deepEqual(await texts(pipe), [1, 2, 3].map(line))
  await writing
}, WINDOWS)

test('odd names', async () => {
  const before = process.cwd()
  const names = ['-', '--json', '-o', 'a b.pdf', 'ñ 文.pdf', "it's.pdf", '%TEMP%.pdf', '$HOME.pdf', '#1?.pdf'].concat(WINDOWS ? [] : ['a"b.pdf', 'line\nbreak.pdf', 'back\\slash.pdf', '*.pdf', '`id`.pdf', '\x1b[31m.pdf'])
  const data = manyPages(2)
  for (const name of names.filter((n) => !WINDOWS || !n.includes('?'))) {
    process.chdir(folder)
    try {
      fs.writeFileSync(name, data)
      const pdf = await open(name)
      // the file is the same one after a change of directory
      process.chdir(before)
      assert.equal(await pdf.pages[1].extractText(), line(2), name)
      await pdf.close()
      process.chdir(folder)
      const out = `${name}.new`
      assert.equal(await pdfblood.rotate(name, 90, { output: out }), out)
      assert.deepEqual(await texts(out), [1, 2].map(line))
      const parts = await pdfblood.split(name, { directory: `${name}.parts` })
      for (const [i, part] of parts.entries()) assert.deepEqual(await texts(part.path), [line(i + 1)], name)
      assert.deepEqual(await texts(await pdfblood.merge([name, { source: name, pages: 2 }])), [1, 2, 2].map(line))
    } finally {
      process.chdir(before)
    }
  }
})

test('password', async () => {
  const name = one('D7-password-latin1.pdf')
  for (const [password, words] of [[undefined, 'needs a password'], ['wrong', 'does not open']]) {
    await assert.rejects(open(name, { password }), (error) => error instanceof PasswordError && error instanceof PdfbloodError && error.code === 'encrypted' &&
      error.name === 'PasswordError' && error.message.includes(words) && !error.message.includes('PDFBLOOD_PASSWORD'))
  }
  const args = await started(() => using_(open(name, { password: 'contraseña' }), async (pdf) => {
    assert.equal(pdf.encrypted, true)
    assert.equal(await pdf.pages[0].extractText() + '\n', command(['text', name], { PDFBLOOD_PASSWORD: 'contraseña' }).toString())
  }))
  assert(!JSON.stringify(args).includes('contrase'))
  // one that no environment can hold opens nothing, and is not told to whoever reads the errors
  for (const call of [(options) => open(name, options), (options) => pdfblood.rotate(name, 90, options)]) {
    await assert.rejects(call({ password: 'secret\0word' }), (error) => error instanceof PasswordError && !inspect(error).includes('secret'))
  }
  // that of the command is not taken
  process.env.PDFBLOOD_PASSWORD = 'contraseña'
  try {
    await assert.rejects(open(name), PasswordError)
  } finally {
    delete process.env.PDFBLOOD_PASSWORD
  }
})

test('selected pages', async () => {
  await using_(open(manyPages(9), { pages: [7, 2, 3, 2] }), async (pdf) => {
    assert.deepEqual([pdf.pageCount, pdf.pages.map((p) => p.pageNumber)], [9, [2, 3, 7]])
    const got = []
    for await (const page of pdf) got.push(await page.extractText())
    assert.deepEqual(got, [2, 3, 7].map(line))
    assert.deepEqual((await pdf.info()).pages.map((p) => p.page), [2, 3, 7])
    assert.throws(() => pdf.page(4), UsageError)
    assert.equal(await pdf.page(7).extractText(), line(7))
  })
  for (const wrong of [[], [0], [10], [1, 10], [1.5], ['x']]) await assert.rejects(open(manyPages(9), { pages: wrong }), (error) => error.code === 'bad_page_range')
})

// ---- Page by page ----

test('pages', async () => {
  await using_(open(manyPages(5)), async (pdf) => {
    assert.deepEqual([pdf.pages.length, pdf.pages.at(-1).pageNumber, pdf.page(5).pageNumber], [5, 5, 5])
    for (const wrong of [0, 6, -1, 1.5, NaN]) assert.throws(() => pdf.page(wrong), (error) => error.code === 'bad_page_range')
    assert.deepEqual(await pdf.pages[4].size(), { width: 612, height: 792, rotation: 0 })
  })
})

test('any order', async () => {
  await using_(open(manyPages(40)), async (pdf) => {
    const order = [1, 2, 3, 9, 10, 11, 4, 40, 39, 38, 12, 12, 13, 1, 2, 4]
    for (const n of order) assert.equal(await pdf.page(n).extractText(), line(n))
    assert.deepEqual(await Promise.all(order.map((n) => pdf.page(n).extractText())), order.map(line))
  })
})

test('reads on in one run', async () => {
  const all = Array.from({ length: 300 }, (_, i) => line(i + 1))
  for (const [runs, read] of [
    [2, async (pdf) => { const out = []; for await (const page of pdf) out.push(await page.extractText()); return out }],
    [3, async (pdf) => { const out = []; for (const page of pdf.pages) out.push(await page.extractText()); return out }],
    [2, (pdf) => Promise.all(pdf.pages.map((page) => page.extractText()))]
  ]) {
    const args = await started(() => using_(open(manyPages(300)), async (pdf) => assert.deepEqual(await read(pdf), all)))
    assert.equal(args.length, runs, JSON.stringify(args.map((a) => a[0])))
  }
})

test('one page leaves nothing running', async () => {
  const before = left()
  const args = await started(async () => {
    const pdf = await open(manyPages(300))
    await pdf.pages[0].extractText()
    await pdf.pages[0].extractText()
    await nothingLeft(before)
  })
  assert.equal(args.length, 2)
})

test('kinds side by side', async () => {
  await using_(open(manyPages(50)), async (pdf) => {
    const before = left()
    for await (const page of pdf) {
      assert.equal(await page.extractText(), line(page.pageNumber))
      assert.equal((await page.extractWords()).length, 5)
      assert.deepEqual(await page.extractTables(), [])
      await Promise.all([0, 1, 2, 3, 4, 5].map((x) => page.crop([x, 0, 612, 792]).extractText()))
      // two processes for each program
      if (page.pageNumber % 10 === 0) await nothingLeft(before + 8)
    }
  })
})

test('tables that go on', async () => {
  // the page before is known in every way of getting to a page
  let found = 0
  for (const name of fs.readdirSync(CASES).filter((n) => n.endsWith('.pdf')).sort()) {
    const out = command(['tables', '--json', one(name)]).toString()
    if (!out.includes('continues_page')) continue
    found++
    const want = JSON.parse(out).pages.map((p) => p.continues_page ?? null)
    await using_(open(one(name), quiet), async (pdf) => assert.deepEqual(await Promise.all(pdf.pages.map((p) => p.continuesPage())), want))
    await using_(open(one(name), quiet), async (pdf) => {
      const got = []
      for (const page of [...pdf.pages].reverse()) got.unshift(await page.continuesPage())
      assert.deepEqual(got, want)
    })
    const args = await started(() => using_(open(one(name), quiet), async (pdf) => {
      for await (const page of pdf) {
        await page.extractTables()
        assert.equal(await page.continuesPage(), want[page.pageNumber - 1])
      }
    }))
    assert(args.length <= 2)
  }
  assert(found > 0)
})

// ---- Trouble ----

test('errors', async () => {
  await assert.rejects(open(path.join(folder, 'there is no such file.pdf')), { code: 'ENOENT' })
  await assert.rejects(open(CASES), { code: 'EISDIR' })
  await assert.rejects(pdfblood.merge([CASES]), { code: 'EISDIR' })
  for (const data of [Buffer.from('no PDF at all'), Buffer.alloc(0)]) await assert.rejects(open(data), (error) => error instanceof PdfbloodError && error.name === 'PdfbloodError' && error.code === 'invalid_pdf')
  await using_(open(manyPages(1)), async (pdf) => {
    await assert.rejects(pdf.pages[0].extractTables({ nonsense: 1 }), UsageError)
    await assert.rejects(pdf.pages[0].extractText({ xTolerance: -1 }), UsageError)
    await assert.rejects(pdf.pages[0].extractText({ xTolerance: NaN }), UsageError)
    // and it goes on
    assert.equal(await pdf.pages[0].extractText(), line(1))
  })
})

test('what is missing is a warning, once', async () => {
  let seen = await warned(() => using_(open(one('C7-truncated-flate.pdf')), async (pdf) => {
    assert.equal(await pdf.pages[0].extractText(), 'first line')
    await pdf.pages[0].extractWords()
    assert.deepEqual(pdf.messages.map((m) => [m.partial, m.code]), [[true, 'damaged_stream']])
  }))
  assert.deepEqual(seen.map((w) => [w.type, w.code]), [['PdfbloodWarning', 'damaged_stream']])
  assert.match(seen[0].text, /^page 1: part of the page could not be read/)
  const told = []
  seen = await warned(() => using_(open(manyPages(6, 4), { onWarning: (message) => told.push(message) }), async (pdf) => {
    const counts = []
    for await (const page of pdf) {
      await page.extractText()
      counts.push(told.length)
    }
    assert.deepEqual(counts, [0, 0, 0, 1, 1, 1])
    assert.deepEqual(pdf.messages, told)
  }))
  assert.deepEqual([seen, told[0].partial], [[], true])
})

test('notes are only for those who ask', async () => {
  const told = []
  const seen = await warned(async () => {
    for (const options of [{}, { onWarning: (message) => told.push(message) }]) {
      await using_(open(one('F5-no-widths.pdf'), { strict: true, ...options }), async (pdf) => assert.equal(await pdf.pages[0].extractText(), 'ABC'))
    }
  })
  assert.deepEqual([seen, told.map((m) => [m.partial, m.code])], [[], [[false, null]]])
})

test('strict', async () => {
  const seen = await warned(() => using_(open(manyPages(6, 4), { strict: true }), async (pdf) => {
    assert.equal(await pdf.page(3).extractText(), line(3))
    for (let i = 0; i < 2; i++) {
      await assert.rejects(pdf.page(4).extractText(), (error) => error instanceof PartialError && error.code === 'damaged_stream' && error.messages.length === 1)
    }
    assert.equal(await pdf.page(5).extractText(), line(5))
    await assert.rejects(pdf.extractMarkdown(), PartialError)
  }))
  assert.deepEqual(seen, [])
  const nine = manyPages(9)
  const cut = nine.subarray(0, nine.indexOf('page 7 of'))
  await assert.rejects(open(cut, { strict: true }), PartialError)
  await assert.rejects(pdfblood.rotate(cut, 90, { strict: true }), PartialError)
  // what the caller throws comes back to the caller
  await assert.rejects(pdfblood.rotate(cut, 90, { onWarning () { throw new RangeError('mine') } }), RangeError)
})

test('closed', async () => {
  const pdf = await open(manyPages(30))
  const page = pdf.pages[0]
  await page.extractText()
  const late = pdf.pages[7].extractText()
  await pdf.close()
  await pdf.close()
  await assert.rejects(late, { code: 'closed' })
  await assert.rejects(page.extractText(), { code: 'closed' })
  await assert.rejects(pdf.info(), { code: 'closed' })
  await assert.rejects(async () => { for await (const _ of pdf) break }, { code: 'closed' })
})

test('the file goes away', async () => {
  const name = path.join(folder, 'gone.pdf')
  fs.writeFileSync(name, manyPages(3))
  await using_(open(name), async (pdf) => {
    fs.unlinkSync(name)
    await assert.rejects(pdf.pages[0].extractText(), { code: 'io_error' })
  })
})

async function withProgram (program, work) {
  const old = process.env.PDFBLOOD_BINARY
  process.env.PDFBLOOD_BINARY = program
  try {
    await work()
  } finally {
    if (old === undefined) delete process.env.PDFBLOOD_BINARY
    else process.env.PDFBLOOD_BINARY = old
  }
}

test('no program', async () => {
  await withProgram(path.join(folder, 'there is no such program'), async () => {
    await assert.rejects(open(manyPages(1)), (error) => error instanceof PdfbloodError && error.code === 'cannot_start' && error.cause?.code === 'ENOENT')
    await assert.rejects(pdfblood.merge([manyPages(1)]), { code: 'cannot_start' })
  })
  if (WINDOWS) return
  const plain = path.join(folder, 'plain')
  fs.writeFileSync(plain, 'text')
  await withProgram(plain, async () => assert.rejects(open(manyPages(1)), (error) => error.code === 'cannot_start' && error.message.includes('chmod +x')))
})

test('a program that fails', async () => {
  // whatever becomes of the program, the caller gets an error and can go on
  const first = '{"file":"a","page":1,"result":"one","error":null}'
  const limit = '{"file":"a","page":null,"result":null,"error":{"code":"limit_exceeded","message":"too much"}}'
  const info = '{"encrypted":false,"page_count":3,"pages":[{"page":1,"width":1.0,"height":1.0,"rotation":0,"has_text":true}]}'
  const program = path.join(folder, 'stand-in')
  for (const [name, script, code] of [
    ['killed', `echo '${first}'; kill -9 $$`, 'internal_error'],
    ['half a line', `echo '${first}'; printf '{"file":"a","pa'`, 'internal_error'],
    ['at its ceiling', `echo '${first}'; echo '${limit}'; exit 6`, 'limit_exceeded'],
    ['a fault it reports', `echo '${first}'; echo 'pdfblood: error[internal_error]: pdfblood itself failed on this file' >&2; exit 7`, 'internal_error'],
    ['nothing', 'exit 0', 'internal_error']
  ]) {
    fs.writeFileSync(`${program} ${name}`, `#!/bin/sh\nif [ $1 = info ]; then echo '${info}'; exit 0; fi\n${script}\n`, { mode: 0o755 })
    await withProgram(`${program} ${name}`, () => using_(open(one('A1-statement.pdf')), async (pdf) => {
      if (name !== 'nothing') assert.equal(await pdf.pages[0].extractMarkdown(), 'one')
      await assert.rejects(pdf.pages[1].extractMarkdown(), (error) => error instanceof PdfbloodError && error.code === code, name)
      assert.equal((await pdf.pages[0].size()).width, 1)
    }))
  }
}, WINDOWS)

test('a limit of memory', async () => {
  await assert.rejects(open(manyPages(1), { maxMemory: '1M' }), (error) => error instanceof UsageError && error.message.startsWith('maxMemory takes a size'))
  await using_(open(manyPages(3), { maxMemory: 100 * 1024 * 1024 }), async (pdf) => assert.equal(await pdf.pages[2].extractText(), line(3)))
  assert((await pdfblood.rotate(manyPages(3), 90, { maxMemory: '100M' })).length > 0)
})

// ---- New files ----

const twice = async (args, call) => {
  const want = path.join(folder, 'want.pdf')
  command([...args, '-o', want, '--force'])
  const data = fs.readFileSync(want)
  assert.deepEqual(await call({}), data)
  const output = path.join(folder, `${args[0]}-${chance()}.pdf`)
  assert.equal(await call({ output }), output)
  assert.deepEqual(fs.readFileSync(output), data)
}

test('new files are those of the command', async () => {
  const two = one('A8-two-pages.pdf')
  const ten = path.join(folder, 'ten.pdf')
  const data = manyPages(10)
  fs.writeFileSync(ten, data)
  await twice(['merge', ten, '--pages', '2-4', two], (to) => pdfblood.merge([{ source: ten, pages: [2, 3, 4] }, two], to))
  await twice(['rotate', ten, '--by', '90', '--pages', '1,3'], (to) => pdfblood.rotate(ten, 90, { pages: [1, 3], ...to }))
  await twice(['pages', ten, '--keep', '3,1-2'], (to) => pdfblood.selectPages(ten, { keep: [3, 1, 2], ...to }))
  await twice(['pages', ten, '--drop', '4-'], (to) => pdfblood.selectPages(ten, { drop: '4-', ...to }))
  assert.deepEqual(await texts(await pdfblood.merge([{ source: data, pages: 1 }, { source: data, pages: '3' }, { source: ten, pages: new Set([5, 4]) }])), [1, 3, 5, 4].map(line))
  assert.deepEqual(await texts(await pdfblood.selectPages(ten, { keep: 'z-8' })), [10, 9, 8].map(line))
  assert.deepEqual(fs.readFileSync(ten), data, 'a source was changed')
  for (const wrong of [ten, data, undefined, {}]) await assert.rejects(pdfblood.merge(wrong), TypeError)
  await assert.rejects(pdfblood.merge([]), UsageError)
  await assert.rejects(pdfblood.rotate(ten, 45), (error) => error instanceof UsageError && error.message.startsWith('by takes'))
  for (const wrong of [undefined, {}, { keep: 1, drop: 2 }, { keep: [] }, { keep: 11 }, { keep: 0 }, { keep: -1 }]) await assert.rejects(pdfblood.selectPages(ten, wrong), UsageError)
})

test('outputs', async () => {
  const source = manyPages(2)
  const output = path.join(folder, 'out.pdf')
  await pdfblood.rotate(source, 90, { output })
  const first = fs.readFileSync(output)
  await assert.rejects(pdfblood.rotate(source, 180, { output }), (error) => error instanceof OutputExistsError && error.message.includes('overwrite: true') && !error.message.includes('--force'))
  assert.deepEqual(fs.readFileSync(output), first)
  assert.equal(await pdfblood.rotate(source, 180, { output: pathToFileURL(output), overwrite: true }), output)
  assert.notDeepEqual(fs.readFileSync(output), first)
  await assert.rejects(pdfblood.rotate(output, 90, { output, overwrite: true }), UsageError)
  await assert.rejects(pdfblood.rotate(source, 90, { output: path.join(folder, 'no', 'such', 'folder.pdf') }), { code: 'io_error' })
})

test('split', async () => {
  const ten = path.join(folder, 'tens.pdf')
  fs.writeFileSync(ten, manyPages(10))
  const directory = path.join(folder, 'parts')
  const parts = await pdfblood.split(ten, { directory, every: 4 })
  assert.deepEqual(parts.map((p) => [p.firstPage, p.lastPage, path.dirname(p.path), fs.statSync(p.path).size === p.bytes]), [[1, 4, directory, true], [5, 8, directory, true], [9, 10, directory, true]])
  const want = json('split', ten, '--every', '4', '-o', path.join(folder, 'want'), '--json').files
  assert.deepEqual(parts.map((p) => path.basename(p.path)), want.map((p) => path.basename(p.output)))
  const held = await pdfblood.split(fs.readFileSync(ten), { ranges: ['1-2', [9, 10]] })
  assert.deepEqual([await texts(held[0].data), await texts(held[1].data)], [[1, 2].map(line), [9, 10].map(line)])
  assert.equal((await pdfblood.split(ten, { pages: '3-5' })).length, 3)
  await assert.rejects(pdfblood.split(ten, { directory, every: 4 }), OutputExistsError)
  await assert.rejects(pdfblood.split(ten, { bookmarks: true }), UsageError)
})

test('images', async () => {
  const name = one('E1-inline-grey.pdf')
  const want = json('images', name, '-o', path.join(folder, 'images-want'), '--json').images
  assert(want.length > 0)
  const directory = path.join(folder, 'images ñ')
  const written = await pdfblood.extractImages(name, { directory })
  const held = await pdfblood.extractImages(fs.readFileSync(name))
  assert.equal(written.length, want.length)
  want.forEach((image, i) => {
    const data = fs.readFileSync(image.path)
    const { path: _, ...rest } = image
    assert.deepEqual(written[i], { ...rest, path: path.join(directory, path.basename(image.path)) })
    assert.deepEqual(fs.readFileSync(written[i].path), data)
    assert.deepEqual(held[i], { ...rest, data })
  })
  const told = []
  assert.deepEqual(await pdfblood.extractImages(name, { minSize: [1000, 1000], onWarning: (m) => told.push(m.text) }), [])
  assert.match(told[0], /smaller than minSize/)
})

test('forms', async () => {
  const name = path.join(folder, 'form.pdf')
  fs.writeFileSync(name, form())
  const found = await pdfblood.readForm(name)
  assert.deepEqual(found, camel(json('form', name, '--json')))
  assert.deepEqual(found.fields.map((f) => f.name), ['name', 'agree', 'days', 'fixed'])
  const values = { name: 'José (1)', agree: true, days: ['Mon', 'Wed'] }
  const data = path.join(folder, 'values.json')
  fs.writeFileSync(data, JSON.stringify(values))
  const want = command(['form', name, '--fill', data, '-o', '-'])
  const args = await started(async () => {
    assert.deepEqual(await pdfblood.fillForm(name, values), want)
    assert.deepEqual(await pdfblood.fillForm(form(), { ...values, fixed: undefined }), want)
  })
  assert(!JSON.stringify(args).includes('Jos'), 'a value is among the arguments')
  const output = await pdfblood.fillForm(name, values, { output: path.join(folder, 'filled.pdf') })
  assert.deepEqual(fs.readFileSync(output), want)
  const valueOf = async (source) => Object.fromEntries((await pdfblood.readForm(source)).fields.map((f) => [f.name, f.value]))
  assert.deepEqual(await valueOf(output), { name: 'José (1)', agree: 'On', days: ['Mon', 'Wed'], fixed: 'as it is' })
  // what was read can be changed and given back
  const again = await pdfblood.readForm(output)
  again.fields[0].value = 'Ada'
  assert.equal((await valueOf(await pdfblood.fillForm(output, again))).name, 'Ada')
  const flat = await pdfblood.fillForm(output, null, { flatten: true })
  assert.deepEqual((await pdfblood.readForm(flat, quiet)).fields, [])
  assert.match((await texts(flat))[0], /José \(1\)/)
  const none = path.join(folder, 'none.pdf')
  await assert.rejects(pdfblood.fillForm(form(), { name: 'x'.repeat(21), nam: 1, fixed: 'other', days: 'Sun' }, { output: none }), (error) =>
    error instanceof UsageError && error.code === 'bad_value' && ['at most 20', 'no field "nam"', 'fixed', 'days'].every((words) => error.message.includes(words)) && !/Sun|x{9}|other/.test(inspect(error)))
  assert(!fs.existsSync(none))
})

/** Whether a PDF has these words in its objects, which are packed. */
function holds (pdf, words) {
  for (let at = pdf.indexOf('stream\n'); at >= 0; at = pdf.indexOf('stream\n', at + 7)) {
    try {
      if (zlib.inflateSync(pdf.subarray(at + 7), { finishFlush: zlib.constants.Z_SYNC_FLUSH }).includes(words)) return true
    } catch { /* it is not packed this way */ }
  }
  return pdf.includes(words)
}

const XML = fs.readFileSync(one('invoice.xml'), 'utf8')
const BILL = fs.readFileSync(one('invoice.html'), 'utf8')

test('from HTML: PDF/A and files inside, and they come out again', async () => {
  const page = '<!doctype html><html lang="en"><title>Sales</title><h1>Sales</h1>'
  const [html, csv] = ['page.html', 'a b.csv'].map((name) => path.join(folder, name))
  fs.writeFileSync(html, page)
  fs.writeFileSync(csv, 'a;b')
  const made = path.join(folder, 'by-command.pdf')
  const by = (...args) => { command(['from-html', html, '-o', made, '--force', ...args]); return fs.readFileSync(made) }
  for (const kind of ['2b', '2u', '2a', '3b', '3u', '3a']) {
    const pdf = await pdfblood.fromHtml({ file: html }, { pdfA: kind })
    assert(pdf.equals(by('--pdf-a', kind)) && pdf.includes(`<pdfaid:part>${kind[0]}<`) && pdf.includes(`<pdfaid:conformance>${kind[1].toUpperCase()}<`), kind)
  }
  const given = await pdfblood.fromHtml({ file: html }, { pdfA: '3b', attach: [{ file: csv, relation: 'data' }, { name: 'ñ.bin', data: new Uint8Array([0, 255]), type: 'application/x-own' }, { name: 'note.txt', data: 'Zoë' }] })
  const files = await pdfblood.attachments(given)
  assert.deepEqual(files.map(({ data, ...rest }) => rest), [
    { name: 'a b.csv', type: 'text/csv', relation: 'Data', description: null, invoice: null, page: null, bytes: 3, whole: true, fileName: 'a_b.csv' },
    { name: 'note.txt', type: 'text/plain', relation: 'Unspecified', description: null, invoice: null, page: null, bytes: 4, whole: true, fileName: 'note.txt' },
    { name: 'ñ.bin', type: 'application/x-own', relation: 'Unspecified', description: null, invoice: null, page: null, bytes: 2, whole: true, fileName: 'file.bin' }
  ])
  assert.deepEqual(files.map(({ data }) => data.toString('latin1')), ['a;b', 'Zo\u00c3\u00ab', '\0\xff'])
  assert(given.equals(by('--pdf-a', '3b', '--attach', csv, '--attach-relation', 'data', ...[['ñ.bin', '\0\xff', 'application/x-own'], ['note.txt', 'Zo\u00c3\u00ab']].flatMap(([name, data, type], i) => {
    const file = path.join(folder, `held-${i}`)
    fs.writeFileSync(file, data, 'latin1')
    return ['--attach', file, '--attach-name', name, ...(type ? ['--attach-type', type] : [])]
  }))))
  // why a page is refused is in the error, in the words of this library
  const refused = path.join(folder, 'refused.pdf')
  const error = await pdfblood.fromHtml(`${page}<p>\u{f0000}`, { pdfA: '2b', output: refused }).then(() => assert.fail('no error'), (e) => e)
  assert(error.code === 'unsupported_feature' && /PDF\/A-2b file as it is: .*no font has.*nothing was written/.test(error.message) && /'pdfA'/.test(error.message) && !/--/.test(error.message) && !fs.existsSync(refused), error.message)
  for (const [wrong, type, words] of [[{ pdfA: '4' }, UsageError, /^pdfA takes/], [{ pdfA: true }, TypeError, /^pdfA is one of/], [{ attach: 'a.csv' }, TypeError, /list/], [{ attach: ['a.csv'] }, UsageError, /needs a name/], [{ attach: [{ name: 'a' }] }, TypeError, /one of data and file/],
    [{ attach: [{ data: '' }] }, UsageError, /needs a name/], [{ attach: [{ data: 5, name: 'a' }] }, TypeError, /bytes, or as text/], [{ attach: [{ data: '', name: 'a\ud800' }] }, UsageError, /half a letter/], [{ attach: [{ data: '', name: '../a' }] }, UsageError, /^name takes/], [{ attach: [{ data: '', name: 'a', relation: 'friend' }] }, UsageError, /^relation takes/],
    [{ attach: [{ data: '', name: 'a', type: 'x' }] }, UsageError, /^type takes/], [{ attach: [{ data: '', name: 'a' }, { data: '', name: 'a' }] }, UsageError, /; name gives/], [{ pdfA: '2b', attach: [{ data: '', name: 'a' }] }, UsageError, /PDF\/A-2 takes no files/], [{ draft: true }, UsageError, /go with invoice/], [{ draft: 'no' }, TypeError, /true or false/]]) {
    await assert.rejects(pdfblood.fromHtml(page, { ...quiet, ...wrong }), (e) => e instanceof type && words.test(e.message) && !/--/.test(e.message), inspect(wrong))
  }
  const said = await warned(async () => { await pdfblood.fromHtml(page, { attach: [{ data: '', name: 'a', mime: 'text/csv' }] }) })
  assert(said.length === 1 && /a file of attach has no option 'mime'/.test(said[0].text), inspect(said))
})

test('attachments: the names are those of a stranger, and no path is made of them', async () => {
  const stream = (data) => `<</Type/EmbeddedFile/Length ${data.length}>>stream\n${data}\nendstream`
  const names = ['../../../evil.sh', 'C:\\\\Windows\\\\evil.exe', '/etc/passwd', 'a.txt', 'A.TXT', '.bashrc', '-rf']
  const objects = [`<</Type/Catalog/Pages 2 0 R/Names<</EmbeddedFiles<</Names[${names.map((name, i) => `(${i})${4 + 2 * i} 0 R`).join('')}(lost)<</Type/Filespec/F(lost.bin)/EF<</F 99 0 R>>>>]>>>>>>`, '<</Type/Pages/Kids[3 0 R]/Count 1>>', '<</Type/Page/Parent 2 0 R/MediaBox[0 0 99 99]>>',
    ...names.flatMap((name, i) => [`<</Type/Filespec/F(${name})/EF<</F ${5 + 2 * i} 0 R>>>>`, stream(`file ${i}`)])]
  const pdf = Buffer.from(`%PDF-1.7\n${objects.map((o, i) => `${i + 1} 0 obj\n${o}\nendobj\n`).join('')}trailer\n<</Size ${objects.length + 1}/Root 1 0 R>>\n%%EOF\n`, 'latin1')
  const messages = []
  const found = await pdfblood.attachments(pdf, { onWarning: (m) => messages.push(m) })
  assert.deepEqual(found.map((f) => f.name), [...names.map((name) => name.replaceAll('\\\\', '\\')), 'lost.bin'])
  assert.deepEqual(found.map((f) => f.fileName), ['evil.sh', 'evil.exe', 'passwd', 'a.txt', 'A-2.TXT', 'bashrc', 'rf', 'lost.bin'])
  assert(found.every((f, i) => i === names.length ? f.data === null && !f.whole : f.data.toString() === `file ${i}` && f.whole && !('path' in f)), inspect(found))
  assert(messages.some((m) => m.partial && m.code === 'damaged_file' && /lost\.bin.*missing/.test(m.text)), inspect(messages))
  await assert.rejects(pdfblood.attachments(pdf, { strict: true, ...quiet }), PartialError)
  // nothing of them is on a disk on the way, and bytes that look like a line of the program are bytes
  const odd = [Buffer.alloc(9_000_000, '{"name":"x","bytes":3}\n'), Buffer.alloc(0), Buffer.from('\n')]
  const many = await pdfblood.fromHtml('<h1>x', { attach: odd.map((data, i) => ({ name: `${i}.bin`, data })) })
  const seen = []
  const real = fs.promises.mkdtemp
  fs.promises.mkdtemp = (...args) => { seen.push(args); return real(...args) }
  try {
    assert.deepEqual((await pdfblood.attachments(many)).map((f) => f.data.equals(odd[Number(f.name[0])]) && f.data.buffer.byteLength === f.bytes), [true, true, true])
  } finally {
    fs.promises.mkdtemp = real
  }
  assert.deepEqual(seen, [])
  await assert.rejects(pdfblood.attachments(Buffer.from(await pdfblood.fromHtml('<h1>x', { attach: [1, 2].map((i) => ({ name: `${i}`, data: Buffer.alloc(40 << 20) })) })), { maxMemory: '70M' }), (e) => e.code === 'limit_exceeded' && /maxMemory/.test(e.message))
  // a directory is the one of the caller, and nothing comes beside it
  const into = path.join(folder, 'deep')
  const before = fs.readdirSync(folder)
  const written = await pdfblood.attachments(pdf, { directory: into, ...quiet })
  assert.deepEqual(fs.readdirSync(into).sort(), written.filter((f) => f.path).map((f) => path.basename(f.path)).sort())
  assert(written.every((f) => f.path === null || (path.dirname(f.path) === into && !('data' in f))) && fs.readdirSync(folder).filter((n) => n !== 'deep').join() === before.join())
  await assert.rejects(pdfblood.attachments(pdf, { directory: into, ...quiet }), OutputExistsError)
  assert.equal((await pdfblood.attachments(pdf, { directory: into, overwrite: true, ...quiet })).length, names.length + 1)
  assert.deepEqual(await pdfblood.attachments(one('A3-invoice.pdf')), [])
  // a file with a password
  const locked = await pdfblood.encrypt(await pdfblood.fromHtml('<h1>x', { attach: [{ name: 'a.txt', data: 'inside' }] }), { password: SECRET })
  await assert.rejects(pdfblood.attachments(locked), PasswordError)
  const unlocked = []
  const listen = { password: SECRET, strict: true, onWarning: (m) => unlocked.push(m) }
  assert.equal((await pdfblood.attachments(locked, listen))[0].data.toString(), 'inside')
  assert.deepEqual(unlocked, [])
  await pdfblood.attachments(locked, { ...listen, directory: path.join(folder, 'open') })
  assert(unlocked.length === 1 && !unlocked[0].partial && /can be opened by everybody/.test(unlocked[0].text))
})

test('a file that takes more memory than it may is an error, and never an empty or a shorter result', async () => {
  const told = []
  const few = { maxMemory: '64M', onWarning: (m) => told.push(m) }
  const fails = async (work, name) => await assert.rejects(work, (e) => e instanceof PdfbloodError && e.code === 'limit_exceeded' && /maxMemory allows more/.test(e.message), name)
  for (const sizes of [[56], [1, 70, 1], [33, 33]]) {
    const pdf = await pdfblood.fromHtml('<h1>x', { attach: sizes.map((n, i) => ({ name: `${i}`, data: Buffer.alloc(n << 20) })) })
    await fails(pdfblood.attachments(pdf, few), sizes.join())
    if (sizes[1] === 70) await fails(pdfblood.attachments(pdf, { ...few, directory: path.join(folder, 'files') }), 'in a directory')
    assert.deepEqual((await pdfblood.attachments(pdf)).map((f) => f.bytes), sizes.map((n) => n << 20))
  }
  // a small page, and one that holds far more: what is known of the first is not the answer
  const stream = (about, data) => { const z = zlib.deflateSync(data); return Buffer.concat([Buffer.from(`<<${about}/Filter/FlateDecode/Length ${z.length}>>stream\n`), z, Buffer.from('\nendstream')]) }
  const page = (n) => `<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Resources<</Font<</F 3 0 R>>/XObject<</I 6 0 R>>>>/Contents ${n} 0 R>>`
  const objects = ['<</Type/Catalog/Pages 2 0 R>>', '<</Type/Pages/Kids[7 0 R 8 0 R]/Count 2>>', '<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>', stream('', 'BT /F 9 Tf 9 9 Td (small) Tj ET'),
    stream('', `q 99 0 0 99 0 0 cm /I Do Q BT /F 1 Tf ${'1 0 0 1 9 9 Tm (word) Tj '.repeat(400_000)} ET`), stream('/Type/XObject/Subtype/Image/Width 5000/Height 5000/BitsPerComponent 8/ColorSpace/DeviceRGB', Buffer.alloc(75_000_000)), page(4), page(5)]
  const large = Buffer.concat([Buffer.from('%PDF-1.7\n'), ...objects.flatMap((o, i) => [Buffer.from(`${i + 1} 0 obj\n`), Buffer.from(o), Buffer.from('\nendobj\n')]), Buffer.from('trailer\n<</Size 9/Root 1 0 R>>\n%%EOF\n')])
  await fails(pdfblood.extractImages(large, few), 'images')
  const pdf = await open(large, few)
  for (const [name, work] of Object.entries({ info: () => pdf.info(), inspect: () => pdf.inspect(), markdown: () => pdf.extractMarkdown(), text: () => pdf.page(2).extractText() })) await fails(work(), name)
  await pdf.close()
  assert(!told.some((m) => m.partial), inspect(told))
})

test('from HTML with an invoice: what does not agree is an error, and nothing is called valid', async () => {
  const xml = path.join(folder, 'invoice.xml')
  const html = path.join(folder, 'invoice.html')
  fs.writeFileSync(xml, XML)
  fs.writeFileSync(html, BILL)
  const made = path.join(folder, 'by-command.pdf')
  const told = camel(json('from-html', html, '-o', made, '--invoice', xml, '--json')).invoice
  const output = path.join(folder, 'invoiced.pdf')
  assert.deepEqual(await warned(async () => {
    for (const invoice of [XML, Buffer.from(XML), new Uint8Array(Buffer.from(XML)).buffer, { file: xml }, { file: pathToFileURL(xml) }, { data: XML }]) {
      const { data, ...rest } = await pdfblood.fromHtml(BILL, { invoice })
      assert(data.equals(fs.readFileSync(made)))
      assert.deepEqual(rest, { needsReview: false, look: [], invoice: told, pages: 1, bytes: data.length, notes: [] })
    }
    assert(told.profile === 'EN 16931' && told.rules > 40 && told.broken.length === 0 && told.differs.length === 0 && told.total === '1416.00' && told.date === '2026-03-05')
    const file = await pdfblood.fromHtml(BILL, { invoice: XML, output, draft: true })
    assert(file.path === output && !('data' in file) && !('draft' in file) && !file.needsReview && fs.readFileSync(output).equals(fs.readFileSync(made)))
    await assert.rejects(pdfblood.fromHtml(BILL, { invoice: XML, output }), OutputExistsError)
    const [inside] = await pdfblood.attachments(output)
    assert(inside.name === 'factur-x.xml' && inside.invoice === 'EN 16931' && inside.data.toString() === XML && inside.relation === 'Alternative')
    assert.equal((await pdfblood.attachments((await pdfblood.fromHtml(BILL, { invoice: { data: XML, relation: 'source' }, pdfA: '3u' })).data))[0].relation, 'Source')
  }), [])
  // another total on the page, and a rule that is broken
  const other = BILL.replace('1.416,00', '1.461,00')
  const broken = XML.replace('<r:ID>R-2026/0042</r:ID>', '')
  fs.writeFileSync(output, 'older')
  for (const [page, invoice, whys, words] of [[other, XML, ['differs'], /do not agree in 1 place; so/], [BILL, broken, ['broken'], /the XML breaks 1 rule: BR-02; so/], [other, broken, ['broken', 'differs'], /in 1 place, and the XML breaks 1 rule: BR-02; so/]]) {
    for (const more of [{}, { output, overwrite: true }, { strict: true, draft: true }, quiet]) {
      const error = await pdfblood.fromHtml(page, { invoice, ...more }).then(() => assert.fail('no error'), (e) => e)
      assert(error instanceof pdfblood.NeedsReviewError && error.code === 'needs_review' && error.command === 'from-html' && error.marks === 0 && error.inputSum === null && words.test(error.message), inspect(error))
      assert.deepEqual([...new Set(error.look.map((one) => one.why))].sort(), whys)
      assert(error.look.every((one) => one.kind === 'error' && one.in === 'file') && error.invoice.differs.length + error.invoice.broken.length === error.look.length && !('invoice' in error.cause))
      // nor with the error itself, caught or not, and not in another thread
      for (const printed of [inspect(error, { depth: null, showHidden: true }), inspect(new Error('x', { cause: error }), { depth: null }), JSON.stringify(error), ...globalThis.Bun ? [] : [inspect(structuredClone(error), { depth: null })]]) assert(!/1416|1461|0042|2026/.test(printed), printed)
      assert.deepEqual(error.cause.look.map((one) => one.why), error.look.map((one) => one.why))
      // no figure of it can come into a log with the message
      assert(!/1416|1461|0042|2026|valid|--/.test(error.message) && /an older one/.test(error.message) === ('output' in more), error.message)
      assert.equal(fs.readFileSync(output, 'latin1'), 'older')
    }
  }
  assert(/1416\.00/.test((await pdfblood.fromHtml(other, { invoice: XML }).catch((e) => e)).look[0].text))
  const aside = path.join(folder, 'look.pdf')
  const seen = await warned(async () => {
    const back = await pdfblood.fromHtml(other, { invoice: XML, output, overwrite: true, draft: true })
    const put = await pdfblood.fromHtml(other, { invoice: XML, output, overwrite: true, draftOutput: aside })
    assert(back.needsReview && !('path' in back) && !('data' in back) && back.bytes === back.draft.length && put.draftPath === aside && !('path' in put) && back.draft.equals(fs.readFileSync(aside)))
    assert.deepEqual(back.look, put.look)
  })
  assert(seen.length === 2 && seen[0].text === 'the page and the invoice do not agree', inspect(seen))
  assert.equal(fs.readFileSync(output, 'latin1'), 'older')
  const heard = []
  await pdfblood.fromHtml(`${other}<img src="none.png">`, { invoice: XML, draft: true, onWarning: (m) => heard.push(m) })
  assert.deepEqual(heard.map((m) => [m.partial, /none\.png/.test(m.text)]).sort(), [[false, false], [true, true]])
  // what may be right is worth a look, and no error; and its figures are in no message either
  const month = await warned(async () => {
    const made = await pdfblood.fromHtml(BILL.replace('5. März 2026', '03/05/2026'), { invoice: XML, onWarning: (m) => heard.push(m) })
    assert(!made.needsReview && made.look[0].why === 'unsure' && made.look[0].kind === 'warning' && /2026-03-05/.test(made.look[0].text), inspect(made.look))
  })
  assert(month.length === 0 && heard.at(-1).text === 'the page or the invoice can mean something else' && !heard.at(-1).partial)
  // who cannot go on has no file
  const gone = path.join(folder, 'gone.pdf')
  const boom = new Error('boom')
  await assert.rejects(pdfblood.fromHtml(other, { invoice: XML, draftOutput: gone, onWarning () { throw boom } }), (e) => e === boom)
  await assert.rejects(pdfblood.fromHtml(`${BILL}<img src="none.png">`, { invoice: XML, output: gone, strict: true, ...quiet }), PartialError)
  assert(!fs.existsSync(gone))
  // with `strict` an older file stays when something is missing, and not only for an invoice
  for (const [page, more] of [[`${BILL}<img src="none.png">`, { invoice: XML }], ['<h1>x</h1><img src="none.png">', {}], [`<table>${'<tr><td>1<td>2'.repeat(3000)}</table><img src="none.png">`, {}], ['<div id="root"></div><script src="a.js"></script>', {}]]) {
    const told = []
    await assert.rejects(pdfblood.fromHtml(page, { ...more, output, overwrite: true, strict: true, onWarning: (m) => told.push(m) }), PartialError)
    assert(told.some((m) => m.partial) && !told.some((m) => /--/.test(m.text)) && fs.readFileSync(output, 'latin1') === 'older', inspect(told))
  }
  await pdfblood.fromHtml('<h1>x</h1>', { output: gone, strict: true })
  const half = fs.readFileSync(gone).subarray(0, -60)
  for (const work of [(o) => pdfblood.compress(half, o), (o) => pdfblood.encrypt(half, { password: SECRET, ...o }), (o) => pdfblood.decrypt(half, o)]) {
    await assert.rejects(work({ output, overwrite: true, strict: true, ...quiet }), PartialError)
    assert.equal(fs.readFileSync(output, 'latin1'), 'older')
  }
  fs.unlinkSync(gone)
  // what is no invoice
  for (const [invoice, type, words] of [['no tag', TypeError, /XML itself/], ['<a/>', PdfbloodError, /^invoice\.xml cannot be the invoice of a PDF: it is no Cross Industry Invoice/], [XML.replace('UTF-8', 'ISO-8859-1'), PdfbloodError, /another encoding than UTF-8/], [5, TypeError, /one of data and file/], [{ file: 'none.xml' }, Error, /^ENOENT/], [{ file: 'a', data: 'b' }, TypeError, /one of data and file/]]) {
    await assert.rejects(pdfblood.fromHtml(BILL, { invoice, ...quiet }), (e) => e instanceof type && words.test(e.message), inspect(invoice).slice(0, 60))
  }
  await assert.rejects(pdfblood.fromHtml(BILL, { invoice: XML, pdfA: '2b' }), UsageError)
  await assert.rejects(pdfblood.fromHtml(BILL, { invoice: XML, output, draftOutput: output, overwrite: true }), /^UsageError: draftOutput and output are one place/)
  await assert.rejects(pdfblood.fromHtml(BILL, { invoice: XML, draft: true, draftOutput: aside }), UsageError)
})

test('from HTML', async () => {
  const site = path.join(folder, 'site')
  fs.mkdirSync(site)
  const page = "<!doctype html><title>t</title><style>@page{size:300pt 200pt}</style><p>Zoë € <b>17</b><p style='break-before:page'>two"
  const file = path.join(site, 'page.html')
  fs.writeFileSync(file, page)
  const output = await pdfblood.fromHtml({ file }, { output: path.join(folder, 'made.pdf') })
  assert.deepEqual(await texts(output), ['Zoë € 17', 'two'])
  const made = fs.readFileSync(output)
  for (const source of [page, Buffer.from(page), { file: pathToFileURL(file) }]) assert.deepEqual(await pdfblood.fromHtml(source), made)
  await using_(open(await pdfblood.fromHtml(page, { paper: 'A5', landscape: true, margin: '10mm 20mm' })), async (pdf) => {
    const { width, height } = await pdf.pages[0].size()
    assert.deepEqual([Math.round(width), Math.round(height)], [595, 420])
  })
  // pieces of HTML at the top and the foot of each page, and everything half as large
  const framed = await pdfblood.fromHtml(page, { margin: '50pt', scale: 0.5, header: '<b style="font-size:9px" class="title"></b>', footer: '<p style="font-size:9px">é <i class=pageNumber></i>/<i class=totalPages></i></p>' })
  assert.deepEqual((await texts(framed)).map((text) => text.split(/\s+/)), [['t', 'Zoë', '€', '17', 'é', '1/2'], ['t', 'two', 'é', '2/2']])
  // for screen readers; a page that lacks what the standard asks for is refused, with the reasons in the error
  assert.deepEqual([made, await pdfblood.fromHtml(page, { tagged: true })].map((pdf) => holds(pdf, '/StructTreeRoot')), [false, true])
  assert.ok((await pdfblood.fromHtml(page.replace('<!doctype html>', '<!doctype html><html lang=en>'), { pdfUa: true })).includes('pdfuaid'))
  await assert.rejects(pdfblood.fromHtml('<p>x', { pdfUa: true, output: path.join(folder, 'refused.pdf') }), (error) => error instanceof PdfbloodError && error.code === 'unsupported_feature' &&
    /^this page cannot be a PDF\/UA file as it is: .*title.*; .*language.*; nothing was written\. 'tagged' writes/.test(error.message))
  assert.ok(!fs.existsSync(path.join(folder, 'refused.pdf')))
  // a path is never taken for a page
  await assert.rejects(pdfblood.fromHtml(file), TypeError)
  await assert.rejects(pdfblood.fromHtml({ file: path.join(folder, 'no such page.html') }), { code: 'ENOENT' })
  for (const wrong of [{ paper: 'huge' }, { margin: '9in' }, { scale: 3 }]) await assert.rejects(pdfblood.fromHtml(page, wrong), UsageError)
  // a page that is no file has no folder, wherever the process is; `base` names one, and `allow` lets in more
  const other = path.join(folder, 'other')
  fs.mkdirSync(other)
  fs.writeFileSync(path.join(other, 'a.css'), "p::before{content:'styled '}")
  const linked = '<link rel=stylesheet href=a.css><p>x'
  const outside = `<link rel=stylesheet href='${pathToFileURL(path.join(other, 'a.css'))}'><p>x`
  assert.deepEqual(await texts(await pdfblood.fromHtml(linked, { base: other })), ['styled x'])
  for (const allow of [other, [other], pathToFileURL(other)]) assert.deepEqual(await texts(await pdfblood.fromHtml(outside, { base: site, allow })), ['styled x'])
  const before = process.cwd()
  process.chdir(other)
  try {
    for (const [source, words] of [[linked, /`base` names one/], [outside, /outside the folder/], ['<link rel=stylesheet href=../a.css><p>x', /a\.css/]]) {
      const told = []
      assert.deepEqual(await texts(await pdfblood.fromHtml(source, { onWarning: (m) => told.push(m) })), ['x'])
      assert.equal(told[0].partial, true)
      assert.match(told[0].text, words)
    }
  } finally {
    process.chdir(before)
  }
  const told = []
  await pdfblood.fromHtml("<p style='colour:red'>x", { strict: true, onWarning: (m) => told.push(m.partial) })
  assert.deepEqual(told, [false])
  await assert.rejects(pdfblood.fromHtml(linked, { strict: true }), PartialError)
  await assert.rejects(pdfblood.fromHtml(page, { paper: 'A4\0' }), UsageError)
})

function scriptsOf () {
  const require = createRequire(import.meta.url)
  return require(path.join(path.dirname(MODULE.startsWith('file:') ? fileURLToPath(MODULE) : require.resolve(MODULE)), 'scripts.js'))
}

test('a page that waits for its scripts', async () => {
  const blank = '<!doctype html><title>A shop with a rather long name, and more</title><script type=module src=/app.js></script><body><div id=root></div><noscript>You need to enable JavaScript to run this app.</noscript>'
  const file = path.join(folder, 'app.html')
  fs.writeFileSync(file, blank)
  const waits = async (page) => {
    const told = []
    await pdfblood.fromHtml(page, { onWarning: (m) => told.push(m) })
    return told.some((m) => m.partial && m.text.includes('scripts are not run') && m.text.includes('docs/node.md#'))
  }
  for (const page of [blank, { file }, Buffer.from(blank), '<SCRIPT>draw()</SCRIPT><p>Loading&nbsp;...', '<canvas id=c></canvas><script>new Chart()', '<body><!-- <p>the whole invoice, with all that is on it, in words --><script src=a.js></script>']) assert.equal(await waits(page), true, String(page))
  for (const page of [
    '<h1>Invoice 17</h1><p>Two shelves of oak, to be paid in thirty days<script>track()</script>', '<p>short', '<script>1</script><img src=data:,>', '<script>1</script><svg></svg>',
    '<script type="application/ld+json">{"name":"x"}</script><p>short', `<script>1</script>${'<p>'.repeat(50000)}The page of an invoice that is long enough to be one`
  ]) assert.equal(await waits(page), false, page.slice(0, 80))
  await assert.rejects(pdfblood.fromHtml(blank, { strict: true }), PartialError)
  // made to be slow: with the square of their length these would take hours
  const start = performance.now()
  const { waitsForScripts } = scriptsOf()
  for (const part of ['<script', '<script>', '<!--', '<', '<a', '</script', '<p>', '&nbsp;', ' ', '<script type=', '<template></template>', '<script></script>', '<!---->', '<a >']) {
    waitsForScripts(Buffer.from(part.repeat(2e6 / part.length)).toString())
    assert(performance.now() - start < 20_000, `${part}: ${performance.now() - start} ms`)
  }
})

test('what is encrypted or damaged', async () => {
  const name = one('D7-password-latin1.pdf')
  await assert.rejects(pdfblood.merge([name, manyPages(1)]), PasswordError)
  const told = []
  const out = await pdfblood.rotate(name, 90, { password: 'contraseña', onWarning: (m) => told.push(m) })
  assert(told.some((m) => m.text.includes('the output is not') && !m.partial))
  await using_(open(out), async (pdf) => assert.equal(pdf.encrypted, false))
  const ten = manyPages(10)
  const cut = ten.subarray(0, ten.indexOf('page 7 of'))
  const seen = await warned(async () => {
    const merged = await pdfblood.merge([ten, { source: cut, pages: '1-2' }, { source: cut, pages: 1 }])
    assert.deepEqual((await texts(merged)).slice(10), [1, 2, 1].map(line))
  })
  assert(seen.length > 0 && seen.every((w) => !w.text.includes(os.tmpdir())), 'a message names a temporary file')
  await assert.rejects(pdfblood.merge([ten, Buffer.from('no PDF')]), { code: 'invalid_pdf' })
})

// ---- Whole files anew ----

const SECRET = 'geheim ß und 文 lang genug'
const OWNER = 'the owner of it all'
const permissions = (pdf) => /\/P (-?\d+)/.exec(pdf.toString('latin1'))?.[1]

test('compress', async () => {
  const ten = path.join(folder, 'ten.pdf')
  const data = manyPages(10)
  fs.writeFileSync(ten, data)
  const picture = one('E1-inline-grey.pdf')
  let n = 0
  for (const [name, options, args] of [
    [ten, {}, []], [ten, { for: 'archive' }, ['--for', 'archive']], [picture, { for: 'screen' }, ['--for', 'screen']], [ten, { maxSize: '5MB', for: 'print' }, ['--max-size', '5MB', '--for', 'print']],
    [ten, { maxSize: 100_000 }, ['--max-size', '100000']]
  ]) {
    const { input, output, outputMark, ...want } = camel(json('compress', name, ...args, '-o', `want${++n}.pdf`, '--json'))
    const bytes = fs.readFileSync(path.join(folder, `want${n}.pdf`))
    assert.deepEqual(await pdfblood.compress(name, options), { ...want, data: bytes })
    assert.deepEqual(await pdfblood.compress(fs.readFileSync(name), options), { ...want, data: bytes })
    const to = path.join(folder, `got${n}.pdf`)
    assert.deepEqual(await pdfblood.compress(name, { ...options, output: to }), { ...want, path: to })
    assert.deepEqual(fs.readFileSync(to), bytes)
    assert.deepEqual(await pdfblood.compress(name, { ...options, dryRun: true }), want)
    assert.equal(bytes.length, want.bytes)
  }
  const small = await pdfblood.compress(data)
  assert(small.bytes < small.bytesBefore && small.bytesBefore === data.length)
  assert.deepEqual(await texts(small.data), Array.from({ length: 10 }, (_, i) => line(i + 1)))
  // the memory belongs to the caller
  new Uint8Array(small.data.buffer).fill(0)
  assert.deepEqual(fs.readFileSync(ten), data, 'a source was changed')
  const output = path.join(folder, 'got1.pdf')
  await assert.rejects(pdfblood.compress(ten, { output }), OutputExistsError)
  assert.equal((await pdfblood.compress(ten, { output: pathToFileURL(output), overwrite: true })).path, output)
  // the command would put a file into it
  const inside = path.join(folder, 'folder')
  fs.mkdirSync(inside)
  for (const call of [pdfblood.compress, pdfblood.decrypt, pdfblood.encrypt, (source, to) => pdfblood.rotate(source, 90, to)]) {
    await assert.rejects(call(ten, { password: SECRET, output: inside, overwrite: true }), (error) => error instanceof UsageError && error.message.includes('is a directory'))
  }
  assert.deepEqual(fs.readdirSync(inside), [])
  await assert.rejects(pdfblood.compress(ten, { maxSize: 300 }), (error) => error.code === 'limit_exceeded' && /it still has \d+/.test(error.message))
  for (const wrong of [{ for: 'web' }, { maxSize: 'big' }, { maxSize: 0 }, { maxSize: -1 }, { maxSize: 10, for: 'archive' }, { dryRun: true, output: 'x.pdf' }]) {
    await assert.rejects(pdfblood.compress(ten, wrong), (error) => error instanceof UsageError && !error.message.includes('--'), JSON.stringify(wrong))
  }
  // a file with a password keeps it
  const locked = await pdfblood.encrypt(ten, { password: SECRET })
  await assert.rejects(pdfblood.compress(locked), { name: 'PasswordError', message: 'the document needs a password' })
  const still = await pdfblood.compress(locked, { password: SECRET })
  assert.equal(still.encrypted, true)
  assert.match(still.notes.join(), /opens with the password that was given/)
  await assert.rejects(open(still.data), PasswordError)
  const opened = await pdfblood.compress(locked, { password: SECRET, decrypt: true })
  assert.deepEqual([opened.encrypted, (await texts(opened.data)).length], [undefined, 10])
})

test('encrypt and decrypt', async () => {
  const two = one('A8-two-pages.pdf')
  const want = await texts(two)
  const plain = await pdfblood.decrypt(two)
  assert.deepEqual(plain, command(['decrypt', two, '-o', '-']))
  assert.deepEqual(await texts(plain), want)
  let n = 0
  const sources = [two, fs.readFileSync(two), new Uint8Array(fs.readFileSync(two)).buffer, pathToFileURL(two)]
  await Promise.all(sources.flatMap((source) => [undefined, OWNER].map(async (ownerPassword) => {
    const output = path.join(folder, `locked${++n}.pdf`)
    assert.equal(await pdfblood.encrypt(source, { password: SECRET, ownerPassword, output }), output)
    for (const locked of [output, fs.readFileSync(output), await pdfblood.encrypt(source, { password: SECRET, ownerPassword })]) {
      await assert.rejects(open(locked), PasswordError)
      const pdf = await open(locked, { password: SECRET })
      assert.equal(await pdf.pages[0].extractText(), want[0])
      await pdf.close()
      for (const password of ownerPassword ? [SECRET, ownerPassword] : [SECRET]) {
        assert.deepEqual(await texts(await pdfblood.decrypt(locked, { password })), want)
        const to = path.join(folder, `open${++n}.pdf`)
        assert.equal(await pdfblood.decrypt(locked, { password, output: to }), to)
        assert.deepEqual(await texts(to), want)
      }
      await assert.rejects(pdfblood.decrypt(locked, { password: 'other' }), { name: 'PasswordError', code: 'encrypted', message: 'the password does not open the document' })
      await assert.rejects(pdfblood.decrypt(locked), { name: 'PasswordError', message: 'the document needs a password' })
      await assert.rejects(pdfblood.encrypt(locked, { password: 'other' }), PasswordError)
    }
  })))
  // every letter goes in as it is, also at the edges
  for (const password of [' blanks ', '-', '--force', '"quoted" \\ $HOME %PATH% `x`', '文書 пароль', '\u{1f511}'.repeat(8), 'x'.repeat(127), '#1']) {
    assert.deepEqual(await texts(await pdfblood.decrypt(await pdfblood.encrypt(two, { password }), { password })), want, password)
  }
  // what the program would take for a password that was forgotten
  const plainBytes = fs.readFileSync(two)
  for (const [data, password] of [[plainBytes, '%PDF-1.7'], [Buffer.concat([Buffer.from('junk\nand more\n'), plainBytes]), SECRET], [Buffer.concat([Buffer.from('\n'), plainBytes]), ' %PDF- x']]) {
    const odd = await pdfblood.encrypt(data, { password, ownerPassword: OWNER })
    assert.deepEqual(await texts(await pdfblood.decrypt(odd, { password })), want)
    assert.deepEqual(await texts((await pdfblood.compress(Buffer.concat([Buffer.from('junk\n'), odd]), { password, decrypt: true, ...quiet })).data), want)
  }
  // what readers are asked
  for (const [allow, option] of [['none', 'none'], ['all', 'all'], [['print', 'copy'], 'print,copy'], [new Set(['forms']), 'forms'], [[], 'none']]) {
    const like = command(['encrypt', two, '--allow', option, '-o', '-'], { PDFBLOOD_PASSWORD: SECRET })
    assert.equal(permissions(await pdfblood.encrypt(two, { password: SECRET, allow })), permissions(like), option)
  }
  for (const wrong of [undefined, {}, { password: '' }, { password: 'a\nb' }, { password: 'a\rb' }, { password: 'a\0b' }, { password: 'half \ud83d' }, { password: 'x'.repeat(128) }, { password: SECRET, ownerPassword: '' },
    { password: SECRET, allow: ['prnt'] }, { password: SECRET, ownerPassword: SECRET, allow: 'none' }]) await assert.rejects(pdfblood.encrypt(two, wrong), UsageError, JSON.stringify(wrong))
  for (const wrong of [null, 5, Buffer.from('x')]) await assert.rejects(pdfblood.encrypt(two, { password: wrong }), TypeError)
  // that of the environment is not ours
  process.env.PDFBLOOD_PASSWORD = SECRET
  try {
    await assert.rejects(pdfblood.encrypt(two, {}), UsageError)
    await assert.rejects(pdfblood.decrypt(path.join(folder, 'locked1.pdf')), PasswordError)
  } finally {
    delete process.env.PDFBLOOD_PASSWORD
  }
  const told = []
  await pdfblood.encrypt(two, { password: '1234', onWarning: (m) => told.push(m) })
  assert(told.length === 1 && !told[0].partial && told[0].text.includes('easy to guess') && !told[0].text.includes('1234'))
  // one password opens the file in both forms of its letters; with a second one there is no room for that, which is said
  const word = 'contraseña muy larga'
  const apart = await pdfblood.encrypt(two, { password: word, onWarning: (m) => told.push(m) })
  for (const password of [word, word.normalize('NFD')]) assert.deepEqual(await texts(await pdfblood.decrypt(apart, { password })), want)
  assert.equal(told.length, 1)
  await pdfblood.encrypt(two, { password: word, ownerPassword: OWNER, onWarning: (m) => told.push(m) })
  assert(told.length === 2 && !told[1].partial && told[1].text.includes('Preview and Safari may not open it'))
})

test('a password is seen by nobody', async () => {
  const two = one('A8-two-pages.pdf')
  const real = childProcess.spawn
  const seen = []
  const written = []
  childProcess.spawn = (program, args, options) => {
    seen.push(inspect([args, options], { depth: null, maxArrayLength: null, maxStringLength: null }))
    const child = real(program, args, options)
    if (child.stdin) {
      const write = child.stdin.write
      child.stdin.write = function (data, ...rest) {
        if (data instanceof Uint8Array && Buffer.from(data).includes('geheim')) written.push(data)
        return write.call(this, data, ...rest)
      }
    }
    if (LINUX && child.pid) for (const file of ['cmdline', 'environ']) seen.push(fs.readFileSync(`/proc/${child.pid}/${file}`, 'latin1'))
    return child
  }
  const onWarning = (m) => seen.push(inspect(m))
  try {
    const output = path.join(folder, 'locked.pdf')
    const both = { password: SECRET, ownerPassword: `${OWNER} geheim`, onWarning }
    seen.push(inspect(await pdfblood.encrypt(two, { ...both, output })))
    const locked = await pdfblood.encrypt(fs.readFileSync(two), both)
    assert(!locked.includes('geheim'))
    for (const source of [output, locked]) {
      await pdfblood.decrypt(source, { password: SECRET, onWarning })
      seen.push(inspect(await pdfblood.compress(source, { password: SECRET, onWarning }), { depth: null }))
    }
    const wrong = [
      pdfblood.encrypt(two, { ...both, output }), pdfblood.encrypt(locked, both), pdfblood.encrypt(path.join(folder, 'none.pdf'), both), pdfblood.encrypt(Buffer.from('no PDF'), both), pdfblood.encrypt(two, { password: `${SECRET}\n` }),
      pdfblood.encrypt(two, { password: `${SECRET}\ud800` }), pdfblood.encrypt(two, { password: `${SECRET}\t` }), pdfblood.encrypt(two, { password: SECRET.repeat(9) }), pdfblood.encrypt(two, { ...both, allow: 'x' }), pdfblood.encrypt(two, { ...both, maxMemory: 'x' }),
      pdfblood.decrypt(locked, { password: `${SECRET}!` }), pdfblood.compress(locked, { password: `${SECRET}!` }), pdfblood.compress(locked, { password: SECRET, maxSize: 9 }), pdfblood.decrypt(locked, { password: SECRET, signal: AbortSignal.timeout(1) }),
      pdfblood.encrypt(two, { ...both, output: path.join(folder, 'no', 'folder.pdf') })
    ]
    for (const result of await Promise.allSettled(wrong)) if (result.status === 'rejected') seen.push(inspect(result.reason, { depth: null, showHidden: true }), String(result.reason.stack))
  } finally {
    childProcess.spawn = real
  }
  assert(seen.length > 40)
  for (const text of seen) assert(!text.includes('geheim'), text)
  // and the memory that they went through is empty, and nobody else's
  assert(written.length > 10)
  for (const data of written) assert(data.every((byte) => byte === 0) && data.buffer.byteLength === data.length)
})

// ---- Personal data ----

const ACCOUNTS = 'A26-accounts.pdf'
const INVOICE = 'A3-invoice.pdf'
/** One whose font is not in the file. */
const REFUSED = 'A3-invoice.pdf'
const DOUBTS = ['signs', 'cut', 'raised', 'right_to_left', 'table', 'fields', 'heads', 'merged', 'rows', 'joined', 'place', 'order', 'words', 'borders', 'numbers', 'unread', 'shapes', 'lost']
/** A list as the command takes it. */
function listed (name, words) {
  const file = path.join(folder, name)
  fs.writeFileSync(file, words.map((word) => `${word}\n`).join(''))
  return file
}

test('personal data is that of the command', async () => {
  const list = listed('names.txt', ['Cable', 'Ann'])
  let found = 0
  for (const name of [ACCOUNTS, INVOICE, 'A1-statement.pdf', 'A8-two-pages.pdf']) {
    const file = one(name)
    for (const [options, args] of [[{}, []], [{ profile: 'court', sure: 'low' }, ['--profile', 'court', '--sure', 'low']], [{ types: ['name', 'date'], show: true, pages: 1 }, ['--types', 'name,date', '--show', '--pages', '1']],
      [{ texts: ['Cable', 'Ann'], unexplained: true }, ['--text-file', list, '--strict']]]) {
      const want = camel(json('pii', file, ...args, '--json'))
      delete want.input
      for (const source of [file, fs.readFileSync(file)]) {
        const got = await pdfblood.pii(source, { ...options, ...quiet })
        assert.deepEqual(got, want, `${name} ${args}`)
        found += got.findings.length
      }
    }
    for (const [options, args] of [[{ texts: ['Cable', 'Ann'] }, ['--text-file', list]], [{ profile: 'all', sure: 'low', mark: 'label' }, ['--profile', 'all', '--sure', 'low', '--mark', 'label']],
      [{ areas: [{ page: 1, box: [0, 0, 200, 200] }], underBoxes: true, mark: 'GONE' }, ['--area', '1:0,0,200,200', '--under-boxes', '--mark', 'GONE']]]) {
      const want = command(['redact', file, ...args, '-o', '-'])
      for (const source of [file, fs.readFileSync(file)]) {
        const got = await pdfblood.redact(source, { ...options, ...quiet, draft: true })
        assert(want.length > 500 && want.equals(got.needsReview ? got.draft : got.data), `${name} ${args}`)
        assert.equal(got.bytes, want.length)
      }
    }
  }
  assert(found > 5)
})

test('redact', async () => {
  const file = one(INVOICE)
  assert((await texts(file)).join().includes('Cable'))
  const output = path.join(folder, 'new.pdf')
  const done = await pdfblood.redact(file, { texts: ['Cable'], output })
  assert(done.path === output && !('data' in done) && !done.needsReview && done.marks === 1 && done.look.length === 0)
  assert(!(await texts(output)).join().includes('Cable') && !fs.readFileSync(output).includes('Cable'))
  await assert.rejects(pdfblood.redact(file, { texts: ['Cable'], output }), OutputExistsError)
  assert.equal((await pdfblood.redact(file, { texts: ['Cable'], output, overwrite: true })).path, output)
  fs.unlinkSync(output)
  // what pii found, whole or less of it
  const finds = await pdfblood.pii(one(ACCOUNTS), { sure: 'low', ...quiet })
  assert(finds.findings.length > 0)
  const by = await pdfblood.redact(one(ACCOUNTS), { finds, ...quiet })
  assert(by.marks > 0 && Object.keys(by.types).length > 0)
  // a filter that leaves nothing is no order to give the paper back as it is
  for (const more of [{}, { dryRun: true }, { draft: true }, { areas: [] }, { texts: [], types: [], profile: undefined }, { types: '' }]) await assert.rejects(pdfblood.redact(one(ACCOUNTS), { finds: { ...finds, findings: [] }, ...more }), /finds has no findings/)
  assert.equal((await pdfblood.redact(one(ACCOUNTS), { finds: { ...finds, findings: [] }, areas: [{ page: 1, box: [0, 0, 9, 9] }], dryRun: true, ...quiet })).marks, 1)
  await assert.rejects(pdfblood.redact(file, { finds }), { name: 'UsageError', message: 'the list of finds is of another file; make it anew with `pii`' })
  // a list of names has numbers, and each keeps its own
  const told = []
  await pdfblood.redact(file, { texts: ['Cable', 'Nobody\nAtall', 'Cable'], onWarning: (m) => told.push(m.text) })
  assert(told.some((text) => text.includes('number 2 in the order given')), told.join())
  // a list in a file can begin with a heading, and an array never does
  for (const word of ['Item', 'Name', 'Last name, First name']) {
    const all = await pdfblood.pii(file, { texts: [word, 'Cable'], ...quiet })
    assert.deepEqual(all.notFound ?? [], (await texts(file)).join().includes(word) ? [] : [1], word)
    assert.equal((await pdfblood.redact(file, { texts: [word, 'Cable'], dryRun: true, ...quiet })).marks, all.notFound ? 1 : 2, word)
  }
  // with a password, which the new file does not have
  const locked = await pdfblood.encrypt(file, { password: SECRET })
  await assert.rejects(pdfblood.redact(locked, { texts: ['Cable'] }), PasswordError)
  await assert.rejects(pdfblood.pii(locked, {}), PasswordError)
  assert.deepEqual((await pdfblood.pii(locked, { password: SECRET, texts: ['Cable'], ...quiet })).findings.length, (await pdfblood.pii(file, { texts: ['Cable'], ...quiet })).findings.length)
  for (const wrong of [undefined, {}, { texts: [] }, { texts: ['Cable', ' '] }, { texts: ['x\ud800'] }, { types: ['nope'] }, { profile: 'nope' }, { texts: ['Cable'], keepLast: 9 },
    { areas: [{ page: 1, box: [1, 2] }] }, { areas: [{ page: 9, box: [1, 2, 3, 4] }] }, { texts: ['Cable'], dryRun: true, output }]) await assert.rejects(pdfblood.redact(file, wrong), UsageError, JSON.stringify(wrong))
  for (const texts of ['Cable', [5], 5, [null]]) for (const call of [pdfblood.redact, pdfblood.pii]) await assert.rejects(call(file, { texts }), TypeError)
  assert(!fs.existsSync(output))
})

test('a file that a person has to look at first is no result', async () => {
  const file = one('A8-two-pages.pdf')
  const output = path.join(folder, 'new.pdf')
  const drafts = path.join(folder, 'drafts')
  const texts = ['Ann Members']
  fs.mkdirSync(drafts)
  const all = () => fs.readdirSync(folder, { recursive: true }).filter((name) => /pdf/.test(name)).sort()
  const fails = async (options, words = [], source = file) => {
    const seen = await warned(async () => {
      const error = await pdfblood.redact(source, { texts, ...options }).then(() => assert.fail('no error'), (e) => e)
      assert(error instanceof pdfblood.NeedsReviewError && error instanceof PdfbloodError && error.name === 'NeedsReviewError' && error.code === 'needs_review', String(error))
      for (const word of ['on pages 1 and 2', 'draft', 'no new file', ...words]) assert(error.message.includes(word), `${word}: ${error.message}`)
      assert(/^[1-9][0-9]* places? /.test(error.message))
      assert(error.look.some((one) => one.why === 'alone') && error.marks === 0 && error.notes.length > 0 && error.notFound.length === 1)
      // no bytes and no path to a file, and nothing of the paper for whoever prints or sends it
      // names of files can be names of people
      assert(!error.message.includes('.pdf') && !error.message.includes(folder))
      for (const text of [inspect(error, { depth: null, showHidden: true }), JSON.stringify(error)]) assert(!/%PDF|Members|Ann\b/.test(text), text)
      const { cause, message } = globalThis.Bun ? error : structuredClone(error)
      assert(message === error.message)
      assert.deepEqual([cause.code, cause.look, cause.marks, cause.notFound], ['needs_review', error.look, error.marks, error.notFound])
    })
    // the error says it all
    assert.deepEqual(seen, [])
  }
  for (const source of [file, fs.readFileSync(file)]) for (const more of [{}, quiet, { strict: true }, { strict: true, draft: true }, { draft: false }]) await fails(more, [], source)
  await fails({ output }, ['add what has to go', 'not to be sent'])
  assert.deepEqual(all(), [])
  // an older file is the caller's, and stays
  fs.writeFileSync(output, 'older')
  for (const more of [quiet, { strict: true }, { strict: true, draftOutput: path.join(drafts, 'a.pdf') }]) await fails({ output, overwrite: true, ...more }, ['is an older one'])
  assert.equal(fs.readFileSync(output, 'latin1'), 'older')
  assert.deepEqual(all(), ['new.pdf'])

  // who asks for a draft gets one, under a name of its own
  const drafted = command(['redact', file, '--text-file', listed('l.txt', texts), '-o', '-'])
  for (const to of [undefined, output]) {
    const got = await pdfblood.redact(file, { texts, output: to, overwrite: to && true, draft: true, ...quiet })
    assert(got.needsReview === true && !('data' in got) && !('path' in got) && !('draftPath' in got))
    assert(drafted.equals(got.draft) && got.bytes === got.draft.length)
    const aside = path.join(drafts, to ? 'b.pdf' : 'c.pdf')
    const told = []
    const set = await pdfblood.redact(file, { texts, output: to, overwrite: to && true, draftOutput: to ? aside : pathToFileURL(aside), onWarning: (m) => told.push(m) })
    assert(set.needsReview === true && set.draftPath === aside && !('data' in set) && !('path' in set) && !('draft' in set))
    assert(drafted.equals(fs.readFileSync(aside)) && told.some((m) => m.partial))
    await assert.rejects(pdfblood.redact(file, { texts, draftOutput: aside, ...quiet }), OutputExistsError)
    // one that comes to nothing after all leaves none
    const boom = new Error('boom')
    const gone = path.join(drafts, 'gone.pdf')
    await assert.rejects(pdfblood.redact(file, { texts, draftOutput: gone, onWarning () { throw boom } }), (error) => error === boom)
    assert(!fs.existsSync(gone))
  }
  assert.equal(fs.readFileSync(output, 'latin1'), 'older')
  // a file with nothing to look at goes to where it was to go, whatever was said of drafts
  const invoice = one(INVOICE)
  for (const more of [{ draft: true }, { draftOutput: path.join(drafts, 'none.pdf') }]) {
    const done = await pdfblood.redact(invoice, { texts: ['Cable'], output, overwrite: true, ...more })
    assert(done.needsReview === false && done.path === output && !('draft' in done) && !('draftPath' in done))
    const { data } = await pdfblood.redact(invoice, { texts: ['Cable'], ...more })
    assert(data.equals(fs.readFileSync(output)))
  }
  assert(!fs.existsSync(path.join(drafts, 'none.pdf')))
  // drafts have a place of their own
  fs.unlinkSync(output)
  const copy = path.join(folder, 'paper.pdf')
  fs.copyFileSync(file, copy)
  const same = [output, `${folder}${path.sep}.${path.sep}new.pdf`, path.join(drafts, '..', 'new.pdf'), copy]
  if (!WINDOWS) {
    fs.symlinkSync(folder, path.join(folder, 'link'))
    fs.symlinkSync(copy, path.join(folder, 'other.pdf'))
    same.push(path.join(folder, 'link', 'new.pdf'), path.join(folder, 'other.pdf'))
  }
  for (const draftOutput of same) await assert.rejects(pdfblood.redact(copy, { texts, output, draftOutput, overwrite: true, ...quiet }), (e) => e instanceof UsageError && !/--draft|-o /.test(e.message), draftOutput)
  assert(!fs.existsSync(output) && fs.readFileSync(copy).equals(fs.readFileSync(file)))
  await assert.rejects(pdfblood.redact(copy, { texts, output: copy, overwrite: true }), UsageError)
  for (const wrong of [{ draft: true, draftOutput: 'x.pdf' }, { dryRun: true, draft: true }, { dryRun: true, draftOutput: 'x.pdf' }]) await assert.rejects(pdfblood.redact(file, { texts, ...wrong }), UsageError)
  // the reason that counts is the one for which there is no file
  await assert.rejects(pdfblood.redact(file, { texts, draftOutput: path.join(folder, 'no', 'folder.pdf') }), (e) => e.code !== 'unsupported_feature' && !/surname/.test(e.message) && /folder/.test(e.message))
  const dry = await pdfblood.redact(file, { texts, dryRun: true, ...quiet })
  // whether something is left is known only of a finished file
  assert(!('needsReview' in dry) && !('data' in dry) && !('draft' in dry) && !('bytes' in dry) && dry.look.length > 0)
})

test('tag: questions and doubts are an error, and what only a checker refuses is a file', async () => {
  const picture = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAAAAABX3VL4AAAADklEQVR4nGNgaGA48B8ABIUCQKUi1hUAAAAASUVORK5CYII='
  const text = 'The harbour of the old town was built in the year in which the river changed its course, and boats lay on the open beach before that time.'
  const make = async (more) => Buffer.from(await pdfblood.fromHtml(`<!DOCTYPE html><html lang="en"><title>The harbour</title><h1>The harbour</h1><p>${text}</p>${more}</html>`))
  const plain = await make('')
  const asks = await make(`<p><img src="${picture}" width="90" height="90"></p><p>${text}</p>`)
  // nothing to ask, and a checker lets it pass
  assert.deepEqual(await warned(async () => {
    const { data, ...told } = await pdfblood.tag(plain)
    assert(told.needsReview === false && told.checker === 'passes' && told.refused.length === 0 && told.tags.headings === 1 && !told.copied && told.bytes === data.length, inspect(told))
    assert(!('draft' in told) && !('path' in told) && !('open' in told) && !('lookAt' in told))
    const again = await pdfblood.tag(data)
    assert(again.copied && again.needsReview === false && again.checker === null && again.data.equals(data) && again.refused.length === 0)
  }), [])
  // a picture without words
  const output = path.join(folder, 'tagged.pdf')
  const aside = path.join(folder, 'look.pdf')
  assert.deepEqual(await warned(async () => {
    for (const more of [{}, quiet, { strict: true }, { strict: true, draft: true }, { output }, { draft: false }]) {
      const error = await pdfblood.tag(asks, more).then(() => assert.fail('no error'), (e) => e)
      assert(error instanceof pdfblood.NeedsReviewError && error.code === 'needs_review' && error.command === 'tag' && error.marks === 0 && error.notFound.length === 0, inspect(error))
      for (const word of ['1 question is open', 'no new file', '`alt`', 'draft', 'not to be sent']) assert(error.message.includes(word), `${word}: ${error.message}`)
      assert(!/removed|texts|harbour|\.pdf/.test(error.message), error.message)
      const [first] = error.look
      assert(first.why === 'picture' && first.number === 1 && first.page === 1 && first.kind === 'error' && first.boxes.length === 1)
      if (!globalThis.Bun) assert.deepEqual([structuredClone(error).cause.command, structuredClone(error).cause.look], ['tag', error.look.map(({ name, suggestion, quotes, ...one }) => one)])
      assert(JSON.parse(JSON.stringify(error)).command === 'tag' && !fs.existsSync(output))
      // and the way from the error to the answers is as safe as that from a result
      assert(/^[0-9a-f]{16}$/.test(error.inputSum) && error.cause.inputSum === error.inputSum && JSON.parse(JSON.stringify(error)).inputSum === error.inputSum)
      assert((await pdfblood.tag(asks, { alt: { 1: 'A square' }, inputSum: error.inputSum })).needsReview === false)
    }
  }), [])
  fs.writeFileSync(output, 'older')
  await assert.rejects(pdfblood.tag(asks, { output, overwrite: true }), /is an older one/)
  assert.equal(fs.readFileSync(output, 'latin1'), 'older')
  // the questions alone, and the answers for this file and no other
  const dry = await pdfblood.tag(asks, { dryRun: true })
  assert(dry.needsReview === true && !('data' in dry) && !('draft' in dry) && !('bytes' in dry) && dry.look[0].number === 1)
  for (const alt of [{ 1: 'A square' }, new Map([[1, 'A square']])]) {
    const done = await pdfblood.tag(asks, { alt, inputSum: dry.inputSum })
    assert(done.checker === 'passes' && (await pdfblood.tag(done.data, { replace: true, dryRun: true })).descriptionsKept === 1, inspect({ ...done, data: 0 }))
  }
  await assert.rejects(pdfblood.tag(plain, { alt: { 1: 'A square' }, inputSum: dry.inputSum }), (e) => e.look.some((one) => one.why === 'unused' && one.number === 1) && !/A square/.test(inspect(e, { depth: null })))
  assert((await pdfblood.tag(asks, { alt: { 1: '' } })).needsReview === false)
  for (const title of ['Ein \\ud800 "Haus" \u{1f3e0} 港\\', 'a\nb']) assert.equal((await pdfblood.tag(plain, { title })).title.replace(/\s+/g, ' '), title.replace(/\s+/g, ' '))
  // drafts
  const got = await pdfblood.tag(asks, { output, overwrite: true, draft: true })
  assert(got.needsReview === true && !('data' in got) && !('path' in got) && got.bytes === got.draft.length && fs.readFileSync(output, 'latin1') === 'older')
  const set = await pdfblood.tag(asks, { output, overwrite: true, draftOutput: pathToFileURL(aside) })
  assert(set.needsReview === true && set.draftPath === aside && got.draft.equals(fs.readFileSync(aside)))
  await assert.rejects(pdfblood.tag(asks, { draftOutput: aside }), OutputExistsError)
  // a file that is cut at its end, and has nothing else to look at: only the program knows that, and the older file stays all the same
  const cut = plain.subarray(0, plain.length - 60)
  fs.writeFileSync(output, 'older')
  for (const more of [{}, { strict: true }, { strict: true, draft: true }]) {
    await assert.rejects(pdfblood.tag(cut, { output, overwrite: true, ...quiet, ...more }), (e) => e instanceof pdfblood.NeedsReviewError && e.look[0].why === 'other' && e.look[0].kind === 'error' && typeof e.look[0].code === 'string' &&
      /is an older one/.test(e.message) && /only a draft/.test(e.message) && !/`(alt|accept)`/.test(e.message))
    assert.equal(fs.readFileSync(output, 'latin1'), 'older')
  }
  const part = await pdfblood.tag(cut, { output, overwrite: true, draft: true, ...quiet })
  const put = await pdfblood.tag(cut, { output, overwrite: true, draftOutput: aside + '2', ...quiet })
  assert(part.needsReview && !('path' in part) && put.needsReview && !('path' in put) && part.draft.equals(fs.readFileSync(aside + '2')) && fs.readFileSync(output, 'latin1') === 'older')
  // why nothing was made is said by itself, whatever is damaged
  await assert.rejects(pdfblood.tag(cut, { draftOutput: aside + '2', ...quiet }), OutputExistsError)
  // answers for a file that has tags are not passed over, and its sum can be given back
  const sound = (await pdfblood.tag(plain)).data
  await assert.rejects(pdfblood.tag(sound, { title: 'Another', alt: { 7: 'x' }, output, overwrite: true }), (e) => e.look.length === 2 && e.look.every((one) => one.why === 'unused') && /has tags already/.test(e.message) && /`replace: true`/.test(e.message))
  assert.equal(fs.readFileSync(output, 'latin1'), 'older')
  const known = await pdfblood.tag(sound, { dryRun: true })
  assert(/^[0-9a-f]{16}$/.test(known.inputSum) && (await pdfblood.tag(sound, { inputSum: known.inputSum })).copied && (await pdfblood.tag(sound, { inputSum: null, title: 'The harbour' })).copied)
  const boom = new Error('boom')
  const gone = path.join(folder, 'gone.pdf')
  await assert.rejects(pdfblood.tag(one(REFUSED), { lang: 'en', title: 'T', accept: DOUBTS, output: gone, onWarning () { throw boom } }), (error) => error === boom)
  assert(!fs.existsSync(gone))
  // a font that is not in the file: nobody can answer that, so there is a file, and it cannot be overlooked
  const seen = await warned(async () => {
    const done = await pdfblood.tag(one(REFUSED), { lang: 'en', title: 'T', accept: DOUBTS, output, overwrite: true })
    assert(done.needsReview === false && done.checker === 'refused' && done.path === output && done.refused.every((one) => one.reason && Array.isArray(one.pages)) && done.refused.some((one) => one.pages[0] === 1), inspect(done, { depth: null }))
  })
  assert(seen.length === 1 && seen[0].code === 'tag' && /does not pass PDF\/UA: .*is not in the file \(page 1\)/.test(seen[0].text), JSON.stringify(seen))
  const told = []
  await pdfblood.tag(one(REFUSED), { lang: 'en', title: 'T', accept: DOUBTS, strict: true, onWarning: (m) => told.push(m) })
  assert(told.length === 1 && told[0].partial === false && /PDF\/UA/.test(told[0].text), JSON.stringify(told))
  // the name by which a page calls a font is a word of the file
  const nameless = Buffer.from(fs.readFileSync(one('A8-two-pages.pdf'), 'latin1').replace('/F1 3 0 R', '/F2 3 0 R'), 'latin1')
  await assert.rejects(pdfblood.tag(nameless, { title: 'T', lang: 'en', accept: DOUBTS }), (e) => e instanceof pdfblood.NeedsReviewError && /a font is not in the page resources/.test(e.message) && !/F1/.test(inspect(e, { depth: null })))
  // what is no option, no answer or no place
  for (const [wrong, type] of [[{ language: 'en' }, TypeError], [{ alt: ['x'] }, TypeError], [{ alt: { 1: 5 } }, TypeError], [{ alt: { one: 'x' } }, UsageError], [{ alt: { 9: 'x' } }, UsageError], [{ lang: 'no such' }, UsageError], [{ accept: ['nope'] }, UsageError], [{ accept: 'order' }, TypeError],
    [{ title: 'x\ud800' }, UsageError], [{ replace: 'no' }, TypeError], [{ dryRun: true, output }, UsageError], [{ dryRun: true, draft: true }, UsageError], [{ draft: true, draftOutput: aside }, UsageError], [{ output, draftOutput: output, overwrite: true }, UsageError]]) {
    await assert.rejects(pdfblood.tag(asks, wrong), (e) => e instanceof type && !/--|file with answers/.test(e.message), inspect(wrong))
  }
  await assert.rejects(pdfblood.tag(asks, { language: 'en' }), { message: "tag has no option 'language': did you mean 'lang'?" })
  await assert.rejects(pdfblood.tag(asks, {}, { output }), TypeError)
  // a file with a password keeps it
  const locked = await pdfblood.encrypt(plain, { password: SECRET })
  await assert.rejects(pdfblood.tag(locked), PasswordError)
  const still = await pdfblood.tag(locked, { password: SECRET })
  assert(still.encrypted === true && still.needsReview === false)
  await assert.rejects(pdfblood.tag(still.data, { dryRun: true }), PasswordError)
})

test('a program that was ended says so, whatever it had said before', async () => {
  for (const [end, name] of [['kill -KILL $$', 'SIGKILL'], ['exit 137', 'signal 9']]) {
    const program = path.join(folder, `ended${name.length}`)
    fs.writeFileSync(program, `#!/bin/sh\ncat > /dev/null\necho 'pdfblood: error[unsupported_feature]: the surname of a name still stands alone' >&2\n${end}\n`, { mode: 0o755 })
    await withProgram(program, async () => {
      for (const call of [() => pdfblood.redact(manyPages(1), { texts: ['x'] }), () => pdfblood.pii(manyPages(1)), () => pdfblood.rotate(manyPages(1), 90)]) await assert.rejects(call(), (e) => e.code === 'internal_error' && e.message.includes(`ended by`) && e.message.includes(name) && !/surname/.test(e.message))
    })
  }
}, WINDOWS)

test('texts that are found nowhere are told for each call', async () => {
  const file = one(INVOICE)
  const seen = await warned(async () => {
    for (let i = 0; i < 3; i++) {
      const got = await pdfblood.redact(file, { texts: ['Cable', 'Nobody Atall', 'Cable', 'Noone Atall'] })
      assert.deepEqual([got.notFound, got.needsReview], [[2, 4], false])
    }
    assert.deepEqual((await pdfblood.redact(file, { texts: ['Nobody Atall'] })).notFound, [1])
    assert.deepEqual((await pdfblood.redact(file, { texts: ['Cable'] })).notFound, [])
  })
  assert.equal(seen.length, 4, JSON.stringify(seen))
  assert(seen.every((one) => one.code === 'redact' && !/Atall|Cable/.test(one.text)), JSON.stringify(seen))
  // and so is what the new file has lost, and a name in its name
  const locked = await pdfblood.encrypt(file, { password: SECRET })
  const told = await warned(async () => {
    await pdfblood.redact(locked, { texts: ['Cable'], password: SECRET })
    await pdfblood.redact(file, { texts: ['Cable'], output: path.join(folder, 'Cable.pdf') })
  })
  assert(told.length === 2 && told[0].text.includes('needs a password') && told[1].text.includes('the name of the new file'), JSON.stringify(told))
  // whoever listens hears it there
  assert.deepEqual(await warned(() => pdfblood.redact(file, { texts: ['Nobody Atall'], ...quiet })), [])
})

test('options that nobody knows, and values of the wrong kind', async () => {
  const file = one(INVOICE)
  const texts = ['Cable']
  const meant = { type: 'types', find: 'finds', area: 'areas', under_boxes: 'underBoxes', strickt: 'strict', text: 'texts', dry_run: 'dryRun', keep_last: 'keepLast', draft_output: 'draftOutput', ouput: 'output', onwarning: 'onWarning', force: 'overwrite', names: 'texts' }
  for (const [name, right] of Object.entries(meant)) await assert.rejects(pdfblood.redact(file, { texts, [name]: 'geheim' }), (e) => e instanceof TypeError && e.message === `redact has no option '${name}': did you mean '${right}'?`, name)
  await assert.rejects(pdfblood.redact(file, { texts, something: 1 }), /redact has no option 'something'; it has .*texts/)
  await assert.rejects(pdfblood.pii(file, { mark: 'label' }), /pii has no option 'mark'/)
  await assert.rejects(pdfblood.pii(file, { type: ['ssn'] }), /did you mean 'types'/)
  const wrong = { everywhere: 'no', underBoxes: 1, unexplained: null, keepPlaces: 'false', dryRun: 0, draft: 'yes', overwrite: 'no', keepLast: '4', mark: true, profile: ['all'], sure: 1, types: 5, finds: 'x', areas: { page: 1 }, output: 5, draftOutput: true, onWarning: 'x', signal: {}, password: 5, strict: 'no' }
  for (const [name, value] of Object.entries(wrong)) await assert.rejects(pdfblood.redact(file, { texts, [name]: value }), (e) => e instanceof TypeError && e.message.startsWith(`${name} is `), name)
  for (const area of [{ page: 1 }, { box: [0, 0, 1, 1] }, { page: 1, box: [0, 0, 1, 1], pages: 2 }, [1, [0, 0, 1, 1]], 5]) await assert.rejects(pdfblood.redact(file, { areas: [area] }), TypeError)
  for (const call of ['redact', 'pii', 'compress', 'encrypt']) await assert.rejects(pdfblood[call](file, {}, { output: 'x.pdf' }), { name: 'TypeError', message: `${call} takes all its options in one object, and there is something behind it` })
  for (const options of [['Cable'], 'Cable', 5, null]) await assert.rejects(pdfblood.redact(file, options), TypeError)
  // so are those of encrypt and compress: with a misspelled password of the owner everybody would have the rights of one
  await assert.rejects(pdfblood.encrypt(file, { password: SECRET, ownerpassword: OWNER }), { name: 'TypeError', message: "encrypt has no option 'ownerpassword': did you mean 'ownerPassword'?" })
  await assert.rejects(pdfblood.compress(file, { maxsize: '1KB' }), { name: 'TypeError', message: "compress has no option 'maxsize': did you mean 'maxSize'?" })
  // the others go on, and say it, once for each call
  const form = one('N1-filled-form.pdf')
  const calls = {
    open: async (o) => (await pdfblood.open(file, o)).close(), read: (o) => pdfblood.read(file, o), merge: (o) => pdfblood.merge([file], o), rotate: (o) => pdfblood.rotate(file, 90, o), selectPages: (o) => pdfblood.selectPages(file, { keep: 1, ...o }),
    split: (o) => pdfblood.split(file, o), extractImages: (o) => pdfblood.extractImages(file, o), decrypt: (o) => pdfblood.decrypt(file, o), readForm: (o) => pdfblood.readForm(form, o), fillForm: (o) => pdfblood.fillForm(form, { t: 'x' }, o), fromHtml: (o) => pdfblood.fromHtml('<p>x', { fonts: [], ...o })
  }
  for (const [name, call] of Object.entries(calls)) {
    const partials = (seen) => seen.map((one) => one.text ?? one).filter((text) => text.includes('has no option'))
    assert.deepEqual(partials(await warned(() => call({ onwarning: 'geheim' }))), [`${name} has no option 'onwarning': did you mean 'onWarning'?`], name)
    const heard = []
    await call({ pasword: 'x', onWarning: (m) => heard.push(m.text) })
    assert.deepEqual(partials(heard), [`${name} has no option 'pasword': did you mean 'password'?`], name)
    assert.deepEqual(partials(await warned(() => call({}))), [], name)
  }
  assert((await warned(() => pdfblood.merge([{ source: file, page: 1 }]))).some((one) => one.text === "a source of merge has no option 'page': did you mean 'pages'?"))
  // what is not given is not wrong
  assert.equal((await pdfblood.redact(file, { texts, types: undefined, output: undefined, ...quiet })).marks, 1)
})

test('which word it is, as a place in the text that was given', async () => {
  const file = one('A8-two-pages.pdf')
  // blanks at the beginning, whole letters that JavaScript counts as two, and the end of a line
  for (const before of ['', '  ', '\t\u00a0', '\n', '\u{1f511} ', ' \u{1f511}\u{20000} ']) {
    const texts = ['Nobody Atall', `${before}Ann Members `]
    const { look } = await pdfblood.redact(file, { texts, draft: true, ...quiet })
    const words = look.flatMap((one) => one.words ?? []).filter((word) => word.text === 2)
    assert(words.length > 0, JSON.stringify([before, look]))
    for (const { text, from, to } of words) assert(['Ann', 'Members', 'Ann Members'].includes(texts[text - 1].slice(from, to)), JSON.stringify([before, texts[text - 1].slice(from, to)]))
  }
})

test('the status is the judge of a review', async () => {
  // programs that end with 6 and explain it badly or not at all
  const warning = '{"why":"width","kind":"warning","code":null,"page":1,"in":"page","text":"w"}'
  for (const [look, said, status, review, whys] of [['[]', '', 6, true, ['other']], ['[]', 'error[unsupported_feature]: another language', 6, true, ['other']], [`[${warning}]`, 'warning: w', 6, true, ['width', 'other']], [`[${warning}]`, 'warning: w', 0, false, ['width']]]) {
    const program = path.join(folder, `says${status}${whys.length}${said.length}`)
    const report = `{"bytes":13,"pages":1,"marks":1,"marked_pages":[],"types":{},"covers":[],"notes":["n"],"look":${look}}`
    fs.writeFileSync(program, `#!/bin/sh\ncat > /dev/null\nprintf '%s' '%PDF-made up.'\n${said ? `echo 'pdfblood: ${said}' >&2\n` : ''}echo '${report}' >&2\nexit ${status}\n`, { mode: 0o755 })
    await withProgram(program, async () => {
      const got = await pdfblood.redact(manyPages(1), { texts: ['x'], draft: true, ...quiet })
      assert.equal(got.needsReview, review)
      assert(review ? got.draft.length === 13 && !('data' in got) : got.data.length === 13 && !('draft' in got))
      assert.deepEqual(got.look.map((one) => one.why), whys)
      assert(got.look.every((one) => one.text.length > 0))
      if (review) for (const options of [{}, { strict: true }, { strict: true, draft: true }, { output: path.join(folder, 'no.pdf') }]) await assert.rejects(pdfblood.redact(manyPages(1), { texts: ['x'], ...options }), pdfblood.NeedsReviewError)
    })
  }
}, WINDOWS)

test('a text to remove is seen by nobody', async () => {
  const file = one(INVOICE)
  const real = childProcess.spawn
  const seen = []
  childProcess.spawn = (program, args, options) => {
    seen.push(inspect([args, options], { depth: null, maxArrayLength: null, maxStringLength: null }))
    const child = real(program, args, options)
    if (LINUX && child.pid) for (const name of ['cmdline', 'environ']) seen.push(fs.readFileSync(`/proc/${child.pid}/${name}`, 'latin1'))
    return child
  }
  const onWarning = (m) => seen.push(inspect(m))
  const texts = ['Cable', 'Zyxw Vutsr']
  try {
    for (const source of [file, fs.readFileSync(file)]) {
      seen.push(inspect({ ...await pdfblood.redact(source, { texts, onWarning }), data: null }, { depth: null }))
      seen.push(inspect(await pdfblood.pii(source, { texts, onWarning }), { depth: null }))
    }
    const wrong = [{ texts: [...texts, ' '] }, { texts: [...texts, 5] }, { texts: 'Zyxw' }, { texts: ['Zyxw\ud800'] }, { texts, keepLast: 9 }, { texts, output: path.join(folder, 'no', 'folder.pdf') }, { texts, output: folder }, { texts, signal: AbortSignal.timeout(1) }, { texts, strict: true }]
    const calls = [...wrong.map((options) => pdfblood.redact(file, options)), pdfblood.redact(Buffer.from('no PDF'), { texts }), pdfblood.pii(path.join(folder, 'none.pdf'), { texts })]
    for (const result of await Promise.allSettled(calls)) if (result.status === 'rejected') seen.push(inspect(result.reason, { depth: null, showHidden: true }), String(result.reason.stack))
  } finally {
    childProcess.spawn = real
  }
  assert(seen.length > 20)
  for (const text of seen) assert(!/Zyxw|Vutsr/.test(text), text)
})

test('a call that fails leaves no new file', async () => {
  const two = one('A8-two-pages.pdf')
  const locked = await pdfblood.encrypt(manyPages(3, 2), { password: SECRET, ...quiet })
  const output = path.join(folder, 'new.pdf')
  const boom = new Error('boom')
  const calls = [
    // something is missing
    [() => pdfblood.decrypt(locked, { password: SECRET, output, overwrite: true, strict: true }), PartialError],
    [() => pdfblood.decrypt(locked, { password: SECRET, output, overwrite: true, onWarning () { throw boom } }), boom],
    [() => pdfblood.encrypt(two, { password: '1234', output, overwrite: true, onWarning () { throw boom } }), boom],
    [() => pdfblood.compress(locked, { password: SECRET, output, overwrite: true, onWarning () { throw boom } }), boom],
    [async () => {
      const control = new AbortController()
      return await pdfblood.encrypt(two, { password: '1234', output, overwrite: true, signal: control.signal, onWarning () { control.abort(boom); throw boom } })
    }, boom]
  ]
  for (const there of [false, true]) {
    for (const [call, why] of calls) {
      if (there) fs.writeFileSync(output, 'what was there')
      await assert.rejects(call(), typeof why === 'function' ? why : (error) => error === why)
      // With `strict` it stays when something is missing. Else it is gone by then, and a whole file is better than none
      if (there) assert.equal(fs.readFileSync(output, 'latin1').slice(0, 5), why === PartialError ? 'what ' : '%PDF-')
      else assert(!fs.existsSync(output))
    }
  }
  fs.unlinkSync(output)
  // another file has its name by the time that the call fails
  for (const other of [() => { fs.writeFileSync(`${output}.new`, 'x'.repeat(fs.statSync(output).size)); fs.renameSync(`${output}.new`, output) }, () => command(['encrypt', two, '-o', output, '--force'], { PDFBLOOD_PASSWORD: '1234' })]) {
    let kept
    await assert.rejects(pdfblood.encrypt(two, { password: '1234', output, onWarning () { other(); kept = fs.readFileSync(output); throw boom } }), (error) => error === boom)
    assert.deepEqual(fs.readFileSync(output), kept)
    fs.unlinkSync(output)
  }
  assert.deepEqual(fs.readdirSync(folder), ['temporary'])
  // but without `strict` it is there, and one that was never replaced stays
  assert.equal(await pdfblood.decrypt(locked, { password: SECRET, output, ...quiet }), output)
  const before = fs.readFileSync(output)
  await assert.rejects(pdfblood.decrypt(locked, { password: SECRET, output, strict: true }), OutputExistsError)
  await assert.rejects(pdfblood.decrypt(locked, { password: 'other', output, overwrite: true }), PasswordError)
  await assert.rejects(pdfblood.compress(locked, { password: SECRET, output, overwrite: true, maxSize: 1 }), { code: 'limit_exceeded' })
  assert.deepEqual(fs.readFileSync(output), before)
  if (!WINDOWS) assert.equal(await pdfblood.decrypt(locked, { password: SECRET, output: '/dev/null', ...quiet }), '/dev/null')
})

test('a call that is given up leaves no new file', async () => {
  const before = left()
  const source = path.join(folder, 'source.pdf')
  fs.writeFileSync(source, manyPages(30))
  const locked = path.join(folder, 'locked.pdf')
  await pdfblood.encrypt(source, { password: SECRET, output: locked })
  const bytes = { [source]: fs.readFileSync(source), [locked]: fs.readFileSync(locked) }
  const calls = [
    (options) => pdfblood.encrypt(source, { password: SECRET, ownerPassword: OWNER, ...options }), (options) => pdfblood.encrypt(bytes[source], { password: SECRET, ...options }),
    async (options) => (await pdfblood.redact(source, { texts: ['Nobody Atall'], ...quiet, ...options })).path, async (options) => (await pdfblood.redact(bytes[source], { texts: ['Nobody Atall'], ...quiet, ...options })).path,
    (options) => pdfblood.decrypt(locked, { password: SECRET, ...options }), (options) => pdfblood.decrypt(bytes[locked], { password: SECRET, ...options }),
    async (options) => (await pdfblood.compress(locked, { password: SECRET, ...options })).path, async (options) => (await pdfblood.compress(bytes[source], options)).path
  ]
  const reason = new Error('enough')
  const count = { done: 0, stopped: 0 }
  const attempt = async (call, number, wait) => {
    const output = path.join(folder, `out${number}.pdf`)
    const replaces = number % 2 === 1
    if (replaces) fs.writeFileSync(output, 'old')
    const control = new AbortController()
    const got = call({ output, overwrite: replaces, signal: control.signal }).then((path) => path, (error) => error)
    await wait()
    control.abort(reason)
    const result = await got
    if (result === output) {
      count.done++
      assert.equal(fs.readFileSync(output, 'latin1').slice(0, 5), '%PDF-')
    } else {
      assert.equal(result, reason)
      count.stopped++
      if (replaces) assert(['old', '%PDF-'].includes(fs.readFileSync(output, 'latin1').slice(0, 5)), `${call} lost a file`)
      else assert(!fs.existsSync(output), `${call} left a file`)
    }
    fs.rmSync(output, { force: true })
  }
  // in the middle of it: how long they take here and now, so that some are over before
  let number = 0
  const begun = performance.now()
  for (let i = 0; i < 3; i++) await Promise.all(calls.map((call, k) => call({ output: path.join(folder, `out-${i}-${k}.pdf`) }).then((file) => fs.unlinkSync(file))))
  const usual = (performance.now() - begun) / 3
  // on a computer with much else to do fewer have to be enough
  const end = performance.now() + 15_000
  for (let round = 0; round < 40 && performance.now() < end; round++) await Promise.all(calls.map((call) => attempt(call, ++number, () => sleep(chance() * 2 * usual))))
  // when the program has ended long ago, and nobody has heard of it
  for (const call of calls) {
    for (let i = 0; i < 2; i++) {
      await attempt(call, ++number, async () => {
        for (const end = Date.now() + 1000; left() === before && LINUX && Date.now() < end;) await sleep(0)
        busy(60)
      })
    }
  }
  assert(count.done > 5 && count.stopped > 10, JSON.stringify(count))
  await nothingLeft(before)
  assert.deepEqual(fs.readdirSync(folder).sort(), ['locked.pdf', 'source.pdf', 'temporary'])
})

test('a sender that is ended in the middle', async () => {
  const source = path.join(folder, 'large.pdf')
  const pages = 20000
  // what comes behind the last page only takes time to send
  fs.writeFileSync(source, Buffer.concat([manyPages(pages), Buffer.from('%'), Buffer.alloc(40_000_000, 'x')]))
  fs.writeFileSync(path.join(folder, 'page.html'), `<title>t</title>${'<p>x'.repeat(20000)}`)
  const html = await pdfblood.fromHtml({ file: path.join(folder, 'page.html') })
  fs.writeFileSync(path.join(folder, 'send.mjs'), `
import fs from 'node:fs'
const { rotate, encrypt, compress, fromHtml, redact } = await import(process.argv[2])
const [, , , call, output] = process.argv
const [pdf, html] = ['large.pdf', 'page.html'].map((name) => fs.readFileSync(name))
process.stdout.write('go')
const to = { output, overwrite: true, onWarning () {} }
await { rotate: () => rotate(pdf, 90, to), encrypt: () => encrypt(pdf, { password: 'geheim', ...to }), compress: () => compress(pdf, to), html: () => fromHtml(html, to), redact: () => redact(pdf, { texts: ['Nobody Atall'], ...to }) }[call]()
`)
  const module = MODULE.startsWith('file:') ? MODULE : pathToFileURL(createRequire(import.meta.url).resolve(MODULE)).href
  let ended = 0
  const once = async (call, n) => {
    const output = path.join(folder, `sent${call}${n}.pdf`)
    fs.writeFileSync(output, 'old')
    const child = spawn(process.execPath, [...process.execArgv, ...(globalThis.Deno ? ['run', '-A'] : []), 'send.mjs', module, call, output], { cwd: folder, stdio: ['ignore', 'pipe', 'ignore'] })
    await new Promise((resolve) => child.stdout.once('data', resolve))
    await sleep(chance() * 30)
    child.kill(n % 2 ? 'SIGKILL' : 'SIGTERM')
    if (child.exitCode === null && child.signalCode === null) await new Promise((resolve) => child.once('exit', resolve))
    return { call, output }
  }
  const all = []
  for (let n = 0; n < 6; n++) all.push(...await Promise.all(['rotate', 'encrypt', 'compress', 'html', 'redact'].map((call) => once(call, n))))
  await nothingLeft(0, 20_000)
  for (const { call, output } of all) {
    if (fs.readFileSync(output, 'latin1').slice(0, 3) === 'old') { ended++; continue }
    if (call === 'html') { assert.equal(fs.statSync(output).size, html.length); continue }
    const pdf = await open(output, { password: 'geheim' })
    assert.equal(pdf.pageCount, pages, call)
    await pdf.close()
  }
  assert(ended > 5, `${ended}`)
  assert.deepEqual(fs.readdirSync(folder).filter((name) => name.startsWith('.')), [])
}, WINDOWS)

test('a program does not outlive who has started it', async () => {
  fs.writeFileSync(path.join(folder, 'long.pdf'), manyPages(20000))
  fs.writeFileSync(path.join(folder, 'ends.mjs'), `
import childProcess from 'node:child_process'
import { Worker, isMainThread, parentPort } from 'node:worker_threads'
const [module, call, way, output] = process.argv.slice(2)
if (way === 'worker' && isMainThread) {
  const worker = new Worker(new URL(import.meta.url), { argv: process.argv.slice(2) })
  worker.on('message', () => { process.stdout.write('started') })
  // this process lives on, and only the thread is gone
  process.stdin.on('data', async () => { await worker.terminate(); process.stdout.write('ended') }).on('end', () => process.exit())
} else {
  const real = childProcess.spawn
  childProcess.spawn = (...args) => { const child = real(...args); if (isMainThread) process.stdout.write('started'); else parentPort.postMessage('started'); return child }
  const lib = await import(module)
  await { redact: () => lib.redact('long.pdf', { texts: ['Nobody Atall'], output, onWarning () {} }), compress: () => lib.compress('long.pdf', { for: 'archive', output }), rotate: () => lib.rotate('long.pdf', 90, { output }) }[call]()
}
`)
  const module = MODULE.startsWith('file:') ? MODULE : pathToFileURL(createRequire(import.meta.url).resolve(MODULE)).href
  const start = async (call, way, output) => {
    const child = spawn(process.execPath, [...process.execArgv, ...(globalThis.Deno ? ['run', '-A'] : []), 'ends.mjs', module, call, way, output], { cwd: folder, stdio: ['pipe', 'pipe', 'ignore'] })
    const over = new Promise((resolve) => child.once('exit', resolve))
    await new Promise((resolve) => { child.stdout.once('data', resolve); child.once('exit', resolve) })
    return { child, over }
  }
  const before = left()
  let early = 0
  // no list of processes, which every system has in its own way: what counts is that no file comes, however long one waits
  await Promise.all(['redact', 'compress', 'rotate'].map(async (call) => {
    const begun = Date.now()
    await (await start(call, 'none', `${call}.pdf`)).over
    const usual = Date.now() - begun
    assert(fs.existsSync(path.join(folder, `${call}.pdf`)), call)
    await Promise.all((globalThis.Deno || globalThis.Bun ? ['SIGKILL'] : ['SIGKILL', 'SIGTERM', 'worker']).map(async (way) => {
      const output = `${call}-${way}.pdf`
      const { child, over } = await start(call, way, output)
      await sleep(20)
      const done = fs.existsSync(path.join(folder, output))
      if (way === 'worker') {
        const answer = new Promise((resolve) => child.stdout.once('data', resolve))
        child.stdin.write('end')
        await answer
      } else {
        child.kill(way)
        await over
      }
      if (!done) early++
      await sleep(3 * usual + 1000)
      assert(done || !fs.existsSync(path.join(folder, output)), `${call} ${way} wrote its file for nobody`)
      child.stdin.end()
      await over
    }))
  }))
  assert(early >= 2, `${early}`)
  await nothingLeft(before, 2000)
  assert.deepEqual(fs.readdirSync(folder).filter((name) => name.startsWith('.')), [])
})

test('nothing of a file with a password lies in the folder for temporary files', async () => {
  const two = fs.readFileSync(one('A8-two-pages.pdf'))
  const old = process.env.TMPDIR
  // there is none
  process.env.TMPDIR = path.join(folder, 'no such folder')
  try {
    for (const [data, password] of [[two, SECRET], [two, '%PDF-1.7'], [Buffer.concat([Buffer.from('junk\nmore\n'), two]), SECRET]]) {
      const locked = await pdfblood.encrypt(data, { password, ...quiet })
      await pdfblood.decrypt(locked, { password, ...quiet })
      await pdfblood.compress(locked, { password, decrypt: true, ...quiet })
    }
  } finally {
    process.env.TMPDIR = old
  }
}, WINDOWS)

test('a program of another version', async () => {
  // what 0.3.1 says to it
  const program = path.join(folder, 'pdfblood')
  fs.writeFileSync(program, '#!/bin/sh\necho "pdfblood: error[usage]: unknown command $1" >&2\necho "next: pdfblood --help" >&2\nexit 2\n', { mode: 0o755 })
  const old = process.env.PDFBLOOD_BINARY
  process.env.PDFBLOOD_BINARY = program
  try {
    for (const call of [() => pdfblood.rotate(manyPages(1), 90), () => open(manyPages(1)), () => pdfblood.encrypt(manyPages(1), { password: SECRET }), () => pdfblood.encrypt(program, { password: SECRET }), () => pdfblood.compress(program)]) await assert.rejects(call(), { code: 'cannot_start', message: /older than this library/ })
  } finally {
    if (old === undefined) delete process.env.PDFBLOOD_BINARY
    else process.env.PDFBLOOD_BINARY = old
  }
}, WINDOWS)

test('many calls for one output', async () => {
  const two = one('A8-two-pages.pdf')
  const output = path.join(folder, 'one.pdf')
  const boom = new Error('boom')
  let failed = 0
  for (let round = 0; round < 25; round++) {
    const results = await Promise.allSettled(Array.from({ length: 8 }, async (_, i) => {
      await sleep(chance() * 10)
      // some fail when their file is complete, and some are given up on the way
      const more = i % 3 === 0 ? { onWarning () { throw boom } } : i % 3 === 1 ? { signal: AbortSignal.timeout(1 + chance() * 20) } : {}
      return await pdfblood.encrypt(two, { password: '1234', output, overwrite: true, ...more })
    }))
    failed += results.filter((result) => result.status === 'rejected').length
    // two of them end well, and whoever fails does not take their file away
    assert(results.filter((result) => result.status === 'fulfilled').length >= 2)
    assert.equal((await texts(await pdfblood.decrypt(output, { password: '1234' }))).length, 2)
    fs.unlinkSync(output)
  }
  assert(failed > 25)
  assert.deepEqual(fs.readdirSync(folder), ['temporary'])
})

// ---- Giving up, and what is left behind ----

test('a signal', async () => {
  const before = left()
  const name = path.join(folder, 'long.pdf')
  fs.writeFileSync(name, manyPages(20000))
  const reason = new Error('enough')
  await assert.rejects(open(name, { signal: AbortSignal.abort(reason) }), (error) => error === reason)
  await assert.rejects(pdfblood.rotate(name, 90, { signal: AbortSignal.abort() }), { name: 'AbortError' })
  for (const work of [
    (signal) => open(name, { signal }),
    async (signal) => { for await (const page of await open(name, { signal })) await page.extractText() },
    async (signal) => (await open(name, { signal })).extractMarkdown(),
    (signal) => pdfblood.split(name, { signal }),
    (signal) => pdfblood.merge([name, name, fs.readFileSync(name)], { signal, output: path.join(folder, 'never.pdf') })
  ]) {
    const control = new AbortController()
    const timer = setTimeout(() => control.abort(reason), 15)
    await assert.rejects(work(control.signal), (error) => error === reason)
    clearTimeout(timer)
    await nothingLeft(before)
  }
  assert(!fs.existsSync(path.join(folder, 'never.pdf')))
  assert.deepEqual(fs.readdirSync(folder).filter((n) => n.startsWith('.pdfblood')), [])
  // one signal for many files, as when a server ends
  const control = new AbortController()
  const seen = await warned(async () => {
    const pdfs = await Promise.all(Array.from({ length: 30 }, () => open(manyPages(2), { signal: control.signal })))
    for (const pdf of pdfs) await pdf.close()
  })
  assert.deepEqual(seen, [])
})

test('leaving a loop', async () => {
  const before = left()
  const pdf = await open(manyPages(20000))
  for await (const page of pdf) {
    await page.extractText()
    if (page.pageNumber === 3) break
  }
  await nothingLeft(before, 200)
  await assert.rejects(async () => {
    for await (const page of pdf) {
      await page.extractWords()
      throw new Error('mine')
    }
  }, { message: 'mine' })
  await nothingLeft(before, 200)
  assert.equal(await pdf.page(4).extractText(), line(4))
  await pdf.close()
})

/** A script in a small project of its own in the folder of the test, where nothing stays in the way when this process is killed. */
function project (name, text) {
  const lib = path.dirname(MODULE.startsWith('file:') ? fileURLToPath(MODULE) : createRequire(import.meta.url).resolve(MODULE))
  const home = path.join(folder, 'node_modules', 'pdfblood')
  fs.cpSync(lib, path.join(home, 'lib'), { recursive: true })
  fs.copyFileSync(path.join(lib, '..', 'package.json'), path.join(home, 'package.json'))
  fs.writeFileSync(path.join(folder, 'package.json'), '{"private":true}')
  fs.writeFileSync(path.join(folder, name), text)
  return path.join(folder, name)
}

test('a process that forgets to close', async () => {
  const before = left()
  const name = path.join(folder, 'forgotten.pdf')
  fs.writeFileSync(name, manyPages(20000))
  const start = `import { open } from 'pdfblood'
    const pdf = await open(${JSON.stringify(name)})
    for (const page of pdf.pages.slice(0, 3)) await page.extractText()
    console.log('read')\n`
  for (const [ending, status] of [['', 0], ['process.exit(3)', 3], ['throw new Error("x")', 1]]) {
    const script = project('forgets.mjs', (process.versions.deno ? 'import process from "node:process"\n' : '') + start + ending)
    const child = spawn(process.execPath, [...(process.versions.deno ? ['run', '-A'] : []), script], { stdio: ['ignore', 'pipe', 'ignore'], cwd: folder, env: { ...process.env, PDFBLOOD_BINARY: pdfblood.findProgram() } })
    let out = ''
    child.stdout.on('data', (part) => { out += part })
    const code = await Promise.race([new Promise((resolve) => child.on('close', resolve)), sleep(20000, 'it does not end', { ref: false })])
    child.kill()
    assert.deepEqual([out, code], ['read\n', status], ending)
    await nothingLeft(before)
  }
})

test('nobody holds the PDF any more', async () => {
  const before = left()
  await (async () => {
    const pdf = await open(manyPages(20000))
    for (const page of pdf.pages.slice(0, 3)) await page.extractText()
    assert(left() > before)
  })()
  for (let i = 0; i < 50 && left() > before; i++) {
    await sleep(20)
    globalThis.gc()
  }
  assert.equal(left(), before)
}, !LINUX || !globalThis.gc)

test('many at once', async () => {
  const before = left()
  pdfblood.setConcurrency(3)
  try {
    let most = 0
    let done = false
    const watching = (async () => {
      for (; !done; await sleep(2)) most = Math.max(most, left() - before)
    })()
    const source = manyPages(200)
    const works = Array.from({ length: 60 }, async (_, i) => {
      if (i % 3 === 0) return (await pdfblood.rotate(source, 90)).length > 0
      return await using_(open(source), async (pdf) => await pdf.page(i + 1).extractText() === line(i + 1))
    })
    // one that gives up while it waits for its turn
    const control = new AbortController()
    const waiting = pdfblood.rotate(source, 90, { signal: control.signal })
    control.abort()
    await assert.rejects(waiting, { name: 'AbortError' })
    assert((await Promise.all(works)).every(Boolean))
    done = true
    await watching
    // two processes for each program, and those that are just ending
    assert(most <= 12, `${most} processes`)
  } finally {
    pdfblood.setConcurrency(os.cpus().length)
  }
  for (const wrong of [0, -1, 1.5, NaN, '3']) assert.throws(() => pdfblood.setConcurrency(wrong), UsageError)
})

// ---- What the reviewers found ----

/** Keeps this thread at work, as a server does with another request: what happens meanwhile is only seen afterwards. */
function busy (ms) {
  for (const end = performance.now() + ms; performance.now() < end;);
}

test('a call that is given up never gives what it had so far', async () => {
  const name = path.join(folder, 'given-up.pdf')
  fs.writeFileSync(name, manyPages(60))
  const calls = {
    markdown: (pdf) => pdf.extractMarkdown(), info: (pdf) => pdf.info(), inspect: (pdf) => pdf.inspect(), links: (pdf) => pdf.links(),
    page: (pdf) => pdf.page(3).extractText(), size: (pdf) => pdf.page(9).size()
  }
  const reason = new Error('enough')
  let rejected = 0
  /** All of it, for a call that was over before; or the error, and nothing else. */
  const wholeOr = async (got, want, isError, what) => {
    const [value, error] = await got.then((value) => [value], (error) => [undefined, error])
    if (error === undefined) return assert.deepEqual(value, want, what)
    assert(isError(error), `${what}: ${error?.stack}`)
    rejected++
  }
  const whole = await open(name)
  for (const [what, call] of Object.entries(calls)) {
    const want = await call(whole)
    for (const stop of ['abort', 'close']) {
      const control = new AbortController()
      const pdf = await open(name, { signal: control.signal })
      const got = call(pdf)
      got.catch(() => {})
      await sleep(0)
      // the program has ended long ago, and nobody has read what it wrote
      busy(60)
      if (stop === 'abort') control.abort(reason)
      else pdf.close()
      await wholeOr(got, want, (error) => stop === 'abort' ? error === reason : error.code === 'closed', `${what}, ${stop}`)
      await pdf.close()
    }
  }
  await whole.close()
  for (const [what, call] of Object.entries({
    open: async (signal) => { const pdf = await open(name, { signal }); return pdf.pageCount }, read: (signal) => pdfblood.read(name, { signal }), rotate: (signal) => pdfblood.rotate(name, 90, { signal }),
    split: (signal) => pdfblood.split(name, { signal, every: 20 }), form: (signal) => pdfblood.readForm(name, { signal })
  })) {
    const want = await call()
    const control = new AbortController()
    const got = call(control.signal)
    got.catch(() => {})
    await sleep(0)
    busy(60)
    control.abort(reason)
    await wholeOr(got, want, (error) => error === reason, what)
  }
  assert(rejected > 8, `${rejected} were given up`)
})

test('time limits near the time that a call takes', async () => {
  const name = path.join(folder, 'near.pdf')
  fs.writeFileSync(name, manyPages(400))
  const pdf = await open(name)
  const want = [await pdf.extractMarkdown(), await pdf.info(), await pdf.page(400).extractText()]
  await pdf.close()
  const found = { whole: 0, late: 0 }
  for (let round = 0; round < 12; round++) {
    await Promise.all(Array.from({ length: 24 }, async (_, i) => {
      const signal = AbortSignal.timeout(Math.round(4 + chance() * 50))
      try {
        const pdf = await open(name, { signal })
        const got = i % 3 === 0 ? await pdf.extractMarkdown() : i % 3 === 1 ? await pdf.info() : await pdf.page(400).extractText()
        assert.deepEqual(got, want[i % 3])
        found.whole++
        await pdf.close()
      } catch (error) {
        assert.equal(error.name, 'TimeoutError', error.stack)
        found.late++
      }
    }))
  }
  assert(found.late > 0, JSON.stringify(found))
})

test('output that breaks off is no result', async () => {
  const program = path.join(folder, 'broken')
  const info = '{"encrypted":false,"page_count":3,"pages":[{"page":1,"width":1.0,"height":1.0,"rotation":0,"has_text":true}]}'
  const page = (n) => `{"file":"a","page":${n},"result":"text","error":null}`
  const stand = (script) => fs.writeFileSync(program, `#!/bin/sh\ncase "$*" in "info --json --pages 1"*) echo '${info}'; exit 0;; esac\n${script}\n`, { mode: 0o755 })
  await withProgram(program, async () => {
    // half of the JSON, though the program says that all is well
    stand(`printf '{"pages":[{"pa'`)
    await using_(open(one('A1-statement.pdf')), async (pdf) => {
      for (const call of [() => pdf.info(), () => pdf.inspect(), () => pdf.links(), () => pdf.page(2).extractText()]) await assert.rejects(call(), { name: 'PdfbloodError', code: 'internal_error' })
    })
    await assert.rejects(pdfblood.readForm(one('A1-statement.pdf')), { name: 'PdfbloodError', code: 'internal_error' })
    // the last page is there, and then it fails: what it had to say about the file is missing
    for (const end of ['exit 7', 'kill -9 $$']) {
      stand(`echo '${page(2)}'; ${end}`)
      await using_(open(one('A1-statement.pdf')), async (pdf) => assert.rejects(pdf.page(2).extractText(), { code: 'internal_error' }, end))
    }
    // something is missing, and it does not say what
    stand(`case "$*" in *--jsonl*) echo '${page(2)}';; *) echo text;; esac; exit 6`)
    const told = []
    await using_(open(one('A1-statement.pdf'), { onWarning: (m) => told.push(m.partial) }), async (pdf) => {
      assert.equal(await pdf.extractMarkdown(), 'text\n')
      assert.equal(await pdf.page(2).extractText(), 'text')
    })
    assert.deepEqual(told, [true])
    // it took half of the file, and made something of that
    stand('head -c 10 > /dev/null; exec 0<&-; sleep 0.1; echo text')
    await assert.rejects(pdfblood.read(Buffer.alloc(3e6, 'x')), { code: 'io_error' })
  })
}, WINDOWS)

test('no more programs than allowed', async () => {
  const before = left()
  // two processes for each program
  const allowed = 2 * 2
  pdfblood.setConcurrency(2)
  let most = 0
  let done = false
  const watching = (async () => { for (; !done; await sleep(3)) most = Math.max(most, left() - before) })()
  const real = childProcess.spawn
  let running = 0
  let atOnce = 0
  childProcess.spawn = (...args) => {
    const child = real(...args)
    atOnce = Math.max(atOnce, ++running)
    child.once('exit', () => running--)
    return child
  }
  try {
    // long enough that nothing is over before its caller has asked for all of it
    const long = path.join(folder, 'long.pdf')
    fs.writeFileSync(long, manyPages(20000))
    const loops = await Promise.all(Array.from({ length: 12 }, async (_, i) => using_(open(long), async (pdf) => {
      const got = []
      for await (const page of pdf) {
        got.push(await page.extractText())
        if (i % 2 === 0) assert.equal((await page.extractWords()).length, 5)
        // such as a row for a database
        await sleep(30)
        if (got.length === 6) break
      }
      // and one that stays open
      got.push(await pdf.page(7).extractText(), await pdf.page(8).extractText())
      await sleep(50)
      return got
    })))
    for (const got of loops) assert.deepEqual(got, [1, 2, 3, 4, 5, 6, 7, 8].map(line))
    // loops that wait for one another
    const pdfs = await Promise.all(Array.from({ length: 5 }, () => open(long)))
    const nested = async ([pdf, ...rest]) => {
      if (!pdf) return 0
      let count = 0
      for await (const page of pdf) {
        await page.extractText()
        count += 1 + await nested(rest)
        if (page.pageNumber === 2) break
      }
      return count
    }
    assert.equal(await nested(pdfs), 62)
    await Promise.all(pdfs.map((pdf) => pdf.close()))
  } finally {
    childProcess.spawn = real
    done = true
    await watching
    pdfblood.setConcurrency(os.cpus().length)
  }
  assert(atOnce <= 2, `${atOnce} programs`)
  assert(most <= allowed, `${most} processes`)
})

test('a long file, page by page, while others wait', async () => {
  // it gives way again and again, and loses no page and no message
  const source = path.join(folder, 'gives-way.pdf')
  const count = 4000
  fs.writeFileSync(source, manyPages(count, 3000))
  pdfblood.setConcurrency(1)
  try {
    let over = false
    const others = (async () => { let n = 0; for (; !over; n++) await pdfblood.readForm(form()); return n })()
    const told = []
    await using_(open(source, { onWarning: (m) => told.push(m.text) }), async (pdf) => {
      for await (const page of pdf) {
        const words = await page.extractWords()
        if (page.pageNumber !== 3000) assert.equal(words[1].text, String(page.pageNumber))
        assert.deepEqual(await page.extractTables(), [])
        if (page.pageNumber % 200 === 0) await sleep(25)
      }
    })
    over = true
    assert(await others > 3)
    assert.equal(told.filter((text) => text.startsWith('page 3000: ')).length, 1)
  } finally {
    pdfblood.setConcurrency(os.cpus().length)
  }
})

test('bytes belong to the caller', async () => {
  const [alice, bobby] = [manyPages(3), manyPages(3)].map((pdf, i) => i === 0 ? pdf : Buffer.from(pdf.toString('latin1').replaceAll('of the file', 'of an other'), 'latin1'))
  assert.equal(alice.length, bobby.length)
  // memory that is used again
  const pool = Buffer.from(alice)
  await using_(open(pool), async (pdf) => {
    assert.equal(await pdf.page(1).extractText(), line(1))
    pool.set(bobby)
    assert.equal(await pdf.page(2).extractText(), line(2))
  })
  // in the very next statement, before the call has given anything
  for (const give of [(bytes) => bytes, (bytes) => bytes.buffer, (bytes) => new DataView(bytes.buffer)]) {
    const next = new Uint8Array(alice)
    const opening = open(give(next))
    next.set(bobby)
    await using_(opening, async (pdf) => assert.deepEqual([await pdf.page(1).extractText(), await pdf.page(3).extractText()], [line(1), line(3)]))
  }
  // memory that is given away
  const memory = new Uint8Array(alice).buffer
  await using_(open(memory), async (pdf) => {
    structuredClone(memory, { transfer: [memory] })
    assert.equal(memory.byteLength, 0)
    assert.equal(await pdf.page(3).extractText(), line(3))
  })
  // or that the library is to take over, without a copy; a part of a buffer is copied, for the rest of it is not ours
  const whole = new Uint8Array(alice).buffer
  await using_(open(whole, { transfer: true }), async (pdf) => {
    assert.equal(whole.byteLength, 0)
    assert.equal(await pdf.page(3).extractText(), line(3))
  })
  const larger = new Uint8Array(alice.length + 8)
  larger.set(alice)
  await using_(open(larger.subarray(0, alice.length), { transfer: true }), async (pdf) => {
    assert.equal(larger.buffer.byteLength, alice.length + 8)
    larger.fill(0)
    assert.equal(await pdf.page(3).extractText(), line(3))
  })
  const before = left()
  const gone = new Uint8Array(alice)
  structuredClone(gone.buffer, { transfer: [gone.buffer] })
  for (const call of [() => open(gone), () => pdfblood.rotate(gone, 90), () => pdfblood.merge([alice, gone])]) await assert.rejects(call(), (error) => error instanceof PdfbloodError || error instanceof TypeError)
  await nothingLeft(before)
})

test('the file becomes another one', async () => {
  const name = path.join(folder, 'other.pdf')
  fs.writeFileSync(name, manyPages(3))
  await using_(open(name), async (pdf) => {
    assert.equal(await pdf.page(1).extractText(), line(1))
    fs.writeFileSync(`${name}.new`, manyPages(5, 4))
    fs.renameSync(`${name}.new`, name)
    for (const call of [() => pdf.page(2).extractText(), () => pdf.info(), () => pdf.extractMarkdown()]) await assert.rejects(call(), (error) => error.code === 'io_error' && /changed/.test(error.message))
    // whatever is wrong with the other one
    for (const other of [manyPages(1), Buffer.from('no PDF')]) {
      fs.writeFileSync(name, other)
      for (const call of [() => pdf.page(3).extractText(), () => pdf.inspect()]) await assert.rejects(call(), (error) => error.code === 'io_error' && /changed/.test(error.message))
    }
  })
})

test('whether a table goes on is not known when a page cannot be read', async () => {
  await using_(open(tooManyRules(2)), async (pdf) => {
    await assert.rejects(pdf.page(2).continuesPage(), (error) => error.code === 'limit_exceeded' && error.page === 2)
    await assert.rejects(pdf.page(2).extractTables(), (error) => error.code === 'limit_exceeded' && error.page === 2)
  })
  // nor when it is the page before, which nobody has asked for
  const told = []
  await using_(open(tooManyRules(1), { onWarning: (m) => told.push(m) }), async (pdf) => assert.equal(await pdf.page(2).continuesPage(), null))
  assert(told.some((m) => m.partial && m.code === 'limit_exceeded' && m.text.startsWith('page 1: the table search')), JSON.stringify(told))
  await using_(open(tooManyRules(1), { strict: true, pages: [2] }), async (pdf) => {
    assert.deepEqual(await pdf.page(2).extractTables(), [])
    await assert.rejects(pdf.page(2).continuesPage(), PartialError)
  })
})

test('a pipe and a device obey the signal and the limit', async () => {
  const pipes = Array.from({ length: 6 }, (_, i) => path.join(folder, `pipe${i}`))
  for (const pipe of pipes) execFileSync('mkfifo', [pipe])
  const reason = new Error('enough')
  const control = new AbortController()
  const waiting = [...pipes.map((pipe) => open(pipe, { signal: control.signal })), pdfblood.merge([pipes[0], pipes[1]], { signal: control.signal })]
  for (const one of waiting) one.catch(() => {})
  await sleep(50)
  // they do not hold up the files of others, nor the turn of another call
  pdfblood.setConcurrency(1)
  try {
    const got = await Promise.race([texts(one('A8-two-pages.pdf')), sleep(5000, 'held up', { ref: false })])
    assert(Array.isArray(got), got)
  } finally {
    pdfblood.setConcurrency(os.cpus().length)
    // also when something is wrong: they would wait for ever
    control.abort(reason)
  }
  for (const one of waiting) await assert.rejects(one, (error) => error === reason)
  // somebody who writes a part and then nothing more
  const silent = spawn('sh', ['-c', 'exec 3> "$0"; printf %%PDF- >&3; sleep 20', pipes[0]], { stdio: 'ignore' })
  await assert.rejects(open(pipes[0], { signal: AbortSignal.timeout(200) }), { name: 'TimeoutError' })
  silent.kill()
  if (!LINUX) return
  const start = performance.now()
  await assert.rejects(open('/dev/zero', { maxMemory: '64M' }), { code: 'limit_exceeded' })
  await assert.rejects(open('/dev/zero', { signal: AbortSignal.timeout(30) }), { name: 'TimeoutError' })
  assert(performance.now() - start < 20_000)
}, WINDOWS)

test('errors that say what is wrong', async () => {
  const name = one('A3-invoice.pdf')
  const long = 'x'.repeat(3e6)
  for (const call of [() => pdfblood.read(name, { find: long }), () => open(name, { compat: long }), () => pdfblood.fromHtml('<p>', { margin: long })]) await assert.rejects(call(), (error) => error instanceof UsageError && error.message.length < 500)
  for (const files of [{ [long.slice(0, 5000)]: 'x' }, { a: 'x', 'a/b': 'y' }, { 'a/b': 'y', a: 'x' }]) {
    await assert.rejects(pdfblood.fromHtml('<p>x', { files }), (error) => error instanceof UsageError && error.message.startsWith('files: ') && !error.message.includes(os.tmpdir()))
  }
  await using_(open(name), async (pdf) => {
    for (const box of [[5, 5, 1, 1], [0, 0, 0, 10], [NaN, 0, 9, 9], [0, 0, Infinity, 9], [0, 0, 9]]) assert.throws(() => pdf.page(1).crop(box), (error) => error instanceof UsageError && error.code === 'bad_crop')
  })
  await assert.rejects(pdfblood.fillForm(form(), { zzz: 1 }), (error) => error.message.includes('there is no field "zzz"') && !error.message.includes('FILE'))
  const told = []
  await pdfblood.fromHtml(`<img src="${pathToFileURL(path.join(folder, 'x.png'))}">`, { base: CASES, onWarning: (m) => told.push(m.text) })
  assert(told[0].includes('outside the folder') && !told[0].includes('DIR'), told[0])
})

test('a process that ends in the middle leaves no folder', async () => {
  const temporary = path.join(folder, 'left')
  fs.mkdirSync(temporary)
  const name = path.join(folder, 'many.pdf')
  fs.writeFileSync(name, manyPages(3000))
  // Deno tells nobody of the end after an error that nobody catches
  for (const [ending, status] of [['process.exit(3)', 3], ['throw new Error("x")', 1]].slice(0, process.versions.deno ? 1 : 2)) {
    const script = project('ends.mjs', `import fs from 'node:fs'
      import process from 'node:process'
      import { split } from 'pdfblood'
      split(${JSON.stringify(name)})
      setInterval(() => {
        const [made] = fs.readdirSync(${JSON.stringify(temporary)})
        if (made && fs.existsSync(${JSON.stringify(temporary)} + '/' + made + '/new') && fs.readdirSync(${JSON.stringify(temporary)} + '/' + made + '/new').length > 20) { ${ending} }
      }, 1)\n`)
    const child = spawnSync(process.execPath, [...(process.versions.deno ? ['run', '-A'] : []), script], { cwd: folder, env: { ...process.env, PDFBLOOD_BINARY: pdfblood.findProgram(), TMPDIR: temporary, TEMP: temporary, TMP: temporary }, timeout: 20000 })
    assert.equal(child.status, status, child.stderr.toString())
    await sleep(100)
    assert.deepEqual(fs.readdirSync(temporary), [], ending)
  }
})

// ---- The package ----

test('require and import give the same', async () => {
  if (!MODULE.startsWith('file:') && MODULE !== 'pdfblood') return
  const require = createRequire(import.meta.url)
  const cjs = require(MODULE.startsWith('file:') ? fileURLToPath(MODULE).replace(/mjs$/, 'js') : MODULE)
  const names = Object.keys(cjs).sort()
  assert.deepEqual(names, Object.keys(pdfblood).filter((n) => n !== 'default' && n !== 'module.exports').sort())
  for (const name of names) assert.equal(cjs[name], pdfblood[name], name)
})

// ---- Run ----

const wanted = process.argv.slice(2)
const [part, parts] = wanted[0] === '--part' ? wanted.splice(0, 2)[1].split('/').map(Number) : [1, 1]
// when something waits for what never comes, Node.js ends without a word
let now = ''
process.on('exit', (status) => { if (now !== '') console.log(`FAILED: ${now}\nthe tests ended in the middle of it, with status ${status}`) })
let failed = 0
let count = 0
for (const [i, { name, work, skip }] of tests.entries()) {
  if (i % parts !== part - 1) continue
  if (wanted.length > 0 && !wanted.some((words) => name.includes(words))) continue
  if (skip) {
    console.log(`skipped: ${name}`)
    continue
  }
  count++
  now = name
  folder = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'pdfblood test ')))
  // what the library puts into the folder for temporary files has to be gone too
  const temporary = path.join(folder, 'temporary')
  fs.mkdirSync(temporary)
  const old = Object.fromEntries(['TMPDIR', 'TEMP', 'TMP'].map((n) => [n, process.env[n]]))
  for (const n of Object.keys(old)) process.env[n] = temporary
  const began = performance.now()
  let limit
  try {
    await Promise.race([work(), new Promise((resolve, reject) => { limit = setTimeout(() => reject(new Error('it is not over after a minute')), 60_000) })])
    assert.deepEqual(fs.readdirSync(temporary), [], 'something is left in the folder for temporary files')
  } catch (error) {
    failed++
    console.log(`FAILED: ${name}\n${error?.stack ?? error}`)
  } finally {
    clearTimeout(limit)
    if (performance.now() - began > 15_000) console.log(`slow: ${name}, ${Math.round((performance.now() - began) / 1000)} s`)
    for (const [n, value] of Object.entries(old)) {
      if (value === undefined) delete process.env[n]
      else process.env[n] = value
    }
    fs.rmSync(folder, { recursive: true, force: true, maxRetries: 5 })
  }
}
now = ''
console.log(`${count - failed} of ${count} tests passed`)
process.exitCode = failed > 0 ? 1 : 0
setTimeout(() => {
  console.log(`FAILED: something keeps the process alive: ${process.getActiveResourcesInfo?.()}`)
  process.exit(1)
}, 10_000).unref()
