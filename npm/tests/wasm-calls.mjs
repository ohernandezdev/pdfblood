// The calls that the tests of WebAssembly make, for every place that runs JavaScript: nothing here belongs to one of them. What they give is
// compared with what the program gives for the same calls.

/** Bytes as something short that can be compared. */
export function digest (bytes) {
  let a = 0x811c9dc5
  let b = 0x9e3779b9
  for (const byte of bytes) {
    a = Math.imul(a ^ byte, 0x01000193)
    b = Math.imul(b + byte, 0x85ebca6b) ^ (b >>> 13)
  }
  return `${bytes.length}:${(a >>> 0).toString(16)}:${(b >>> 0).toString(16)}`
}

const plain = (value) => value instanceof Uint8Array ? digest(value) : Array.isArray(value) ? value.map(plain)
  : value !== null && typeof value === 'object' ? Object.fromEntries(Object.entries(value).map(([k, v]) => [k, plain(v)])) : value

const SHEET = '<!doctype html><title>t</title><link rel="stylesheet" href="css/a.css"><h1>Zoë €</h1><img src="logo.png"><table border=1><tr><td>17<td>Ωμέγα</table><p class="own">Weight'

// the same small picture without loss and with, some of it transparent
const LOSSLESS = 'UklGRlQAAABXRUJQVlA4TEcAAAAvF8ADELkyRPQ/dlH/6H+ASNumDu7f8eDhKChuG0nNbfaYv3wK2rZhsUtpdwKQSElJScmLEDEA8QtIIhzA11AwAZAw8AAAAAA='
const LOSSY = 'UklGRsQAAABXRUJQVlA4WAoAAAAQAAAAFwAADwAAQUxQSB8AAAABL6AgbQMWVtNuRASSdJAFgyjEEkvzN+qO6H+kA/AZAFZQOCB+AAAAMAQAnQEqGAAQAD6dSpxJpaSioTAIALATiWwAnTKEcDeAAS4FxqDZwJoAAP7+kWlp7+KswBNx6bSH6VKwiNmj5XnWxo/Z78LdBNJTREIHvjOfc678pf/aS77hhkuu+zywO0UBDVQbwe3/zKNkprTzdd+5pj/sixjf9RU3gogA'
const TAGS = `<!doctype html><html lang="en"><title>t</title><h1>One</h1><h3>Two</h3><ul><li>a<li>b</ul><table><tr><th>h<tr><td>d</table><a href="https://example.com">x</a><img alt="words" src="data:image/webp;base64,${LOSSLESS}"><img alt="" src="b.webp">`

/** Pages with boxes of two kinds inside one another, twice so many. @param {number} times */
function nested (times) {
  const kinds = ['<div style="display:flex">', '<div style="display:grid">', '<table><td>', '<div style="columns:2">', '<span style="display:inline-block">', '<fieldset>', '<ul><li>']
  return kinds.flatMap((a) => kinds.map((b) => (a + b).repeat(times) + 'x'))
}

/** The pages that a warning names, and the warning without them and without how many there are. @param {string} text */
function named (text) {
  const [, list, rest] = /^pages? ([0-9][0-9, -]*): (.*)$/s.exec(text) ?? []
  if (list === undefined) return null
  const pages = new Set(list.split(',').flatMap((part) => {
    const [from, to = from] = part.split('-').map(Number)
    return Array.from({ length: to - from + 1 }, (_, i) => from + i)
  }))
  return { pages, rest: rest.replace(/[0-9]+/g, 'N').replace(/\bwere\b/g, 'was').replace(/s\b/g, '') }
}

/** Warnings without those that another one says for the same pages and more. When pages are read one after another, a program reads on ahead, and
 * how far it comes before it has to give way depends on what else the computer does: once it says "pages 39-40" and once "page 40". What is said of
 * all pages at the end holds both. @param {any[][]} said [name, partial, code, text] */
export function settled (said) {
  const all = said.map((one) => ({ one, of: named(one[3]) }))
  return all.filter(({ one, of }, i) => of === null || !all.some((other, j) => i !== j && other.of !== null && other.of.rest === of.rest && one.slice(0, 3).every((x, k) => x === other.one[k]) &&
    [...of.pages].every((page) => other.of.pages.has(page)) && (other.of.pages.size > of.pages.size || j < i))).map(({ one }) => one)
}

/** Every call gets the library, the files by name, and a list for the warnings. */
export const CALLS = {
  async reading (lib, files, told) {
    const out = {}
    const said = []
    for (const [name, data] of Object.entries(files).filter(([name]) => name.endsWith('.pdf'))) {
      const options = { onWarning: (m) => { said.push([name, m.partial, m.code, m.text]) } }
      try {
        const pdf = await lib.open(data, options)
        const pages = []
        for await (const page of pdf) {
          pages.push([await page.extractText(), await page.extractText({ layout: true }), await page.extractWords(), await page.extractTables(), await page.extractMarkdown(), await page.links(), await page.size(), await page.inspect(), await page.continuesPage()])
        }
        out[name] = [pdf.pageCount, pdf.encrypted, pages, await pdf.info(), await pdf.inspect(), await pdf.extractMarkdown({ links: 'all' }), await pdf.links(), (await pdf.page(1).extractChars()).length]
        await pdf.close()
      } catch (error) {
        out[name] = [error.name, error.code, error.message]
      }
    }
    told.push(...settled(said))
    return out
  },
  async settings (lib, files) {
    const pdf = await lib.open(files['A3-invoice.pdf'], { compat: 'pdfplumber' })
    const page = pdf.page(1)
    const { width } = await page.size()
    const out = [await page.crop([0, 0, width / 2, 300]).extractText(), await page.extractTables({ verticalStrategy: 'lines' }), await page.extractWords({ xTolerance: 1 }), await page.extractTable()]
    await pdf.close()
    // words that are options of the command elsewhere
    const words = []
    for (const find of ['Cable', '-o', '--max-memory', '--force', '-']) words.push(await lib.read(files['A3-invoice.pdf'], { find, maxBytes: 4000 }))
    return [...out, ...words]
  },
  async editing (lib, files, said) {
    const options = { onWarning: (m) => { said.push([m.partial, m.text]) } }
    const a = files['A3-invoice.pdf']
    const b = files['Y9-tables.pdf']
    const both = await lib.merge([a, { source: b, pages: '1' }, a], options)
    return [both, await lib.rotate(both, 90, { pages: [1, 3], ...options }), await lib.selectPages(both, { keep: 'z-1', ...options }), await lib.split(both, { ranges: ['1-2', [2, 3]], ...options }),
      await lib.extractImages(await lib.fromHtml('<img src="logo.png">', { files: { 'logo.png': files['logo.png'] }, fonts: [] }))]
  },
  async smaller (lib, files, said) {
    const options = { onWarning: (m) => { said.push([m.partial, m.code, m.text]) } }
    const out = []
    for (const [name, data] of Object.entries(files).filter(([name]) => name.endsWith('.pdf') && !/^locked|password/.test(name))) {
      for (const more of [{}, { for: 'archive' }, { for: 'screen' }, { dryRun: true }, { maxSize: 2000 }]) {
        out.push([name, await lib.compress(data, { ...more, ...options }).catch((error) => [error.name, error.code, error.message])])
      }
    }
    return out
  },
  async personal (lib, files, said) {
    const options = { onWarning: (m) => { said.push([m.partial, m.code, m.text]) } }
    const out = []
    for (const [name, data] of Object.entries(files).filter(([name]) => name.endsWith('.pdf'))) {
      const calls = [() => lib.pii(data, { sure: 'low', show: true, ...options }), () => lib.pii(data, { texts: ['Cable', 'Ann Members'], unexplained: true, ...options }), () => lib.redact(data, { texts: ['Cable', 'Ann Members'], mark: 'label', draft: true, ...options }),
        () => lib.redact(data, { profile: 'all', sure: 'low', underBoxes: true, draft: true, ...options }), () => lib.redact(data, { areas: [{ page: 1, box: [0, 0, 300, 200] }], dryRun: true, ...options })]
      for (const call of calls) out.push([name, await call().catch((error) => [error.name, error.code, error.message])])
    }
    const a = files['A3-invoice.pdf']
    const finds = await lib.pii(a, { texts: ['Cable'], ...options })
    out.push(await lib.redact(a, { finds, draft: true, ...options }), await lib.redact(files['locked.pdf'], { password: 'pass€', texts: ['Cable'], ...options }).catch((error) => [error.name, error.code, error.message]))
    for (const wrong of [{}, { texts: [] }, { texts: ['Cable', ''] }, { texts: 'Cable' }, { texts: ['x\ud800'] }, { types: ['nope'] }, { texts: ['Cable'], keepLast: 9 }, { areas: [{ page: 1, box: [1] }] }, { texts: ['Ann Members'], strict: true }, { texts: ['Ann Members'] }, { text: ['Cable'] }, { texts: ['Cable'], under_boxes: true }, { texts: ['Cable'], everywhere: 'no' }]) {
      out.push(await lib.redact(files['A8-two-pages.pdf'] ?? a, wrong).then(() => 'no error', (error) => [error.name, error.code, error.message, error.look, error.marks, error.notFound, 'draft' in error, 'data' in error]))
    }
    return out
  },
  async tags (lib, files, said) {
    const options = { onWarning: (m) => { said.push([m.partial, m.code, m.text]) } }
    const out = []
    for (const [name, data] of Object.entries(files).filter(([name]) => name.endsWith('.pdf') && !/^locked|password/.test(name))) {
      const calls = [() => lib.tag(data, { dryRun: true, ...options }), () => lib.tag(data, { lang: 'en', title: 'A title', accept: ['order', 'heads'], draft: true, replace: true, ...options })]
      for (const call of calls) out.push([name, await call().catch((error) => [error.name, error.code, error.message])])
    }
    const a = files['A3-invoice.pdf']
    for (const wrong of [{}, { lang: 'xx1' }, { alt: { 99: 'x' } }, { alt: { 0: 'x' } }, { alt: { 1: 5 } }, { alt: ['x'] }, { accept: ['nope'] }, { accept: 'order' }, { title: 'x\ud800' }, { language: 'en' }, { draft: true, draftOutput: 'x.pdf' }, { dryRun: true, draft: true }, { lang: 'en', title: 'x', strict: true, draft: true }, { replace: 'no' }]) {
      out.push(await lib.tag(a, { ...options, ...wrong }).then((made) => ['no error', made.checker], (error) => [error.name, error.code, error.message, error.command, error.look, error.marks, error.notFound, 'draft' in error, 'data' in error]))
    }
    return out
  },
  async forms (lib, files) {
    const form = files['N1-filled-form.pdf']
    const filled = await lib.fillForm(form, { t: 'Grace' })
    return [await lib.readForm(form), filled, (await lib.readForm(filled)).fields, await lib.fillForm(form, { t: 'Zoë' }, { flatten: true, font: files['font.ttf'] })]
  },
  async html (lib, files, said) {
    const options = { onWarning: (m) => { said.push([m.partial, m.text]) } }
    const given = { 'css/a.css': '.own { font-family: "Pdfblood Test"; background: url(../logo.png) } h1::after { content: " 17" }', 'logo.png': files['logo.png'] }
    return [await lib.fromHtml(SHEET, { files: given, fonts: [files['font.ttf']], ...options }), await lib.fromHtml(SHEET, { fonts: [], paper: 'A5', landscape: true, margin: '10mm 20mm', ...options }),
      await lib.fromHtml(files['page.html'], { fonts: [], ...options }),
      await Promise.all([{}, { tagged: true }, { pdfUa: true }].map((one) => lib.fromHtml(TAGS, { files: { 'b.webp': Uint8Array.from(atob(LOSSY), (c) => c.charCodeAt(0)) }, fonts: [], ...one, ...options }))),
      await lib.fromHtml(SHEET, { fonts: [], pdfUa: true, ...options }).catch((error) => [error.name, error.code, error.message])]
  },
  async archives (lib, files, said) {
    const options = { fonts: [files['font.ttf']], onWarning: (m) => { said.push([m.partial, m.code, m.text]) } }
    const failed = (error) => [error.name, error.code, error.message, error.command, error.look, error.invoice, 'draft' in error, 'data' in error]
    const out = []
    const page = '<!doctype html><html lang="en"><title>Sales</title><style>* { font-family: "Pdfblood Test" }</style><h1>AAA</h1>'
    const attach = [{ name: 'sales.csv', data: 'a;b\n1;2', relation: 'data' }, { name: '\u00f1 1.bin', data: new Uint8Array([0, 255, 10]), type: 'application/x-own' }]
    for (const pdfA of ['2b', '2u', '2a', '3b', '3u', '3a']) out.push(await lib.fromHtml(page, { pdfA, ...options }).catch(failed))
    const text = new TextDecoder().decode(files['invoice.html'])
    const xml = files['invoice.xml']
    const other = text.replace('1.416,00', '1.461,00')
    const calls = [() => lib.fromHtml(page, { attach, ...options }), () => lib.fromHtml(page, { pdfA: '3a', pdfUa: true, attach, ...options }), () => lib.fromHtml(page, { pdfA: '2b', attach, ...options }), () => lib.fromHtml(page, { pdfA: '9', ...options }),
      () => lib.fromHtml(`${page}\u{f0000}`, { pdfA: '3b', ...options }), () => lib.fromHtml(text, { invoice: xml, ...options, fonts: [] }), () => lib.fromHtml(text, { invoice: new TextDecoder().decode(xml), attach, ...options, fonts: [] }),
      () => lib.fromHtml(other, { invoice: xml, ...options, fonts: [] }), () => lib.fromHtml(other, { invoice: xml, draft: true, ...options, fonts: [] }), () => lib.fromHtml(text, { invoice: '<a/>', ...options }), () => lib.fromHtml(text, { draft: true, ...options })]
    for (const call of calls) {
      const got = await call().catch(failed)
      out.push(got)
      const pdf = got instanceof Uint8Array ? got : got.data ?? got.draft
      if (pdf) out.push(await lib.attachments(pdf, options))
    }
    for (const [name, data] of Object.entries(files).filter(([name]) => name.endsWith('.pdf'))) out.push([name, await lib.attachments(data, options).catch(failed)])
    return out
  },
  async nesting (lib) {
    const out = []
    for (const page of nested(128)) out.push(await lib.fromHtml(page, { fonts: [], onWarning () {} }).catch((error) => [error.name, error.message]))
    return out
  },
  async errors (lib, files) {
    const a = files['A3-invoice.pdf']
    const calls = [() => lib.open(new Uint8Array(30)), () => lib.open(a, { pages: [7] }), () => lib.selectPages(a, { keep: 9 }), () => lib.rotate(a, 45), () => lib.fillForm(files['N1-filled-form.pdf'], { nobody: 1 }), () => lib.fromHtml('no tag'),
      () => lib.fromHtml('<p>', { files: { '../a.css': '' } }), () => lib.fromHtml('<p>', { paper: 'huge' }), () => lib.open(files['locked.pdf']), () => lib.open(files['locked.pdf'], { password: 'wrong' }), () => lib.fromHtml('<img src=a.png>', { strict: true, fonts: [] }),
      () => lib.open(a, { maxMemory: '1M' }), () => lib.open(a, { signal: AbortSignal.abort(new Error('enough')) })]
    const out = []
    for (const call of calls) out.push(await call().then(() => 'no error', (error) => [error.name, error.code, error.message]))
    const pdf = await lib.open(files['locked.pdf'], { password: 'pass€' })
    return [...out, await pdf.page(1).extractText()]
  }
}

/** Makes all calls. @returns {Promise<Record<string, string>>} */
export async function answers (lib, files) {
  const out = {}
  for (const [name, call] of Object.entries(CALLS)) {
    const said = []
    let value
    try {
      value = plain(await call(lib, files, said))
    } catch (error) {
      value = `${error?.name}: ${error?.message}`
    }
    out[name] = JSON.stringify([value, said])
  }
  return out
}

/** What only an engine inside this process has to do: a file that takes too much ends that call alone. */
export async function faults (lib, files) {
  const problems = []
  const a = files['A3-invoice.pdf']
  const text = async () => { const pdf = await lib.open(a); const got = await pdf.page(1).extractText(); await pdf.close(); return got }
  const want = await text()
  const error = await (async () => { const pdf = await lib.open(files['bomb'], { maxMemory: '64M', onWarning () {} }); for await (const page of pdf) await page.extractText() })().then(() => null, (e) => e)
  if (error?.code !== 'limit_exceeded' || !(error instanceof lib.PdfbloodError)) problems.push(`a file that takes too much memory: ${error?.code} ${error?.message}`)
  if (await text() !== want) problems.push('the next file is not read as before')
  // the calls follow the nesting, and every place has its own idea of how deep they may go
  for (const page of nested(400)) {
    const deep = await lib.fromHtml(page, { fonts: [], onWarning () {} }).then(() => null, (e) => e)
    if (deep !== null && !(deep.code === 'limit_exceeded' && deep.message.includes('nested too deeply'))) problems.push(`${page.slice(0, 60)}: ${deep.code} ${deep.message}`)
  }
  if (await text() !== want) problems.push('the file after a page that is too deep is not read as before')
  // passwords have no place here, and nothing is done with them
  const refused = { 'encrypt is': () => lib.encrypt(a, { password: 'geheim' }), 'decrypt is': () => lib.decrypt(files['locked.pdf'], { password: 'pass€' }), 'compress with a password is': () => lib.compress(files['locked.pdf'], { password: 'pass€' }),
    'the file needs a password, and compress with a password is': () => lib.compress(files['locked.pdf']),
    'tag with a password is': () => lib.tag(files['locked.pdf'], { password: 'pass€' }), 'the file needs a password, and tag with a password is': () => lib.tag(files['locked.pdf']) }
  for (const [what, call] of Object.entries(refused)) {
    const e = await call().then(() => null, (e) => e)
    if (e?.code !== 'unsupported_feature' || !(e instanceof lib.PdfbloodError) || !e.message.startsWith(`${what} not part of the WebAssembly version`)) problems.push(`${what} refused: ${e?.code} ${e?.message}`)
  }
  // what is given up gives nothing, not even what is there already
  for (const what of ['extractMarkdown', 'info', 'inspect', 'links']) {
    for (const way of ['abort', 'close']) {
      const control = new AbortController()
      const pdf = await lib.open(a, { signal: control.signal })
      const got = pdf[what]().then(() => 'a result', (e) => way === 'abort' ? e.message : e.code)
      for (let i = 0; i < 3; i++) await null
      if (way === 'abort') control.abort(new Error('closed'))
      else pdf.close()
      if (await got !== 'closed') problems.push(`${what} after ${way}: ${await got}`)
    }
  }
  // a text that is to go is in no error, and the file is not in what comes back for a person to look at
  for (const options of [{ texts: ['Zyxw Vutsr', 5] }, { texts: ['Zyxw Vutsr'], keepLast: 9 }, { texts: ['Zyxw Vutsr'], maxMemory: '1M' }, { texts: ['Zyxw Vutsr'], signal: AbortSignal.abort(new Error('enough')) }]) {
    const e = await lib.redact(a, options).then(() => null, (e) => e)
    if (e === null || /Zyxw|Vutsr/.test(`${e.message} ${e.stack} ${JSON.stringify(e)}`)) problems.push(`a text in an error: ${e?.message}`)
  }
  // memory that is given away is not copied, and nobody else has it afterwards
  const given = new Uint8Array(files['long.pdf']).buffer
  const taken = await lib.open(given, { transfer: true })
  if (given.byteLength !== 0) problems.push('`transfer` leaves the memory where it was')
  if (!(await taken.page(2).extractText()).includes('BBB')) problems.push('a file that was given away is not read')
  await taken.close()
  // memory that the caller uses again
  const pool = new Uint8Array(files['long.pdf'])
  const opening = lib.open(pool)
  // in the very next statement, before the call has given anything
  pool.fill(32)
  const pdf = await opening.catch((e) => { problems.push(`the bytes of the caller are read after the call: ${e}`); return lib.open(files['long.pdf']) })
  const second = await pdf.page(2).extractText()
  if (await pdf.page(3).extractText().catch(String) !== second) problems.push('the bytes of the caller are used after `open`')
  await pdf.close()
  if (globalThis.navigator?.userAgent === 'Cloudflare-Workers') {
    // A file of 60 MB is more than a Worker can hold, where all together may take 128. Cloudflare ends one that takes more, and `workerd` by
    // itself does not: so what counts is that this is refused before, and that the next call works.
    const large = await lib.open(files['rules']).then(() => null, (e) => e)
    if (large?.code !== 'limit_exceeded' || !large.message.includes('too large for the memory')) problems.push(`a file larger than the place: ${large?.code} ${large?.message}`)
    if (await text() !== want) problems.push('the file after one that is too large is not read as before')
  } else {
    const rules = await lib.open(files['rules'], { strict: true })
    const goes = await rules.page(2).continuesPage().then((n) => `gives ${n}`, (e) => e.code)
    if (goes !== 'limit_exceeded') problems.push(`continuesPage ${goes}`)
    await rules.close()
  }
  const many = await Promise.all(Array.from({ length: 50 }, text))
  if (many.some((one) => one !== want)) problems.push('many at once')
  // the clock of workerd stands still while a request computes, so nothing can come in between there
  if (globalThis.navigator?.userAgent !== 'Cloudflare-Workers') {
    // work without an end, and a time limit
    const late = await (async () => {
      const signal = AbortSignal.timeout(300)
      for (let i = 0; i < 100000; i++) await lib.rotate(files['long.pdf'], 90, { signal })
    })().then(() => null, (e) => e)
    if (late?.name !== 'TimeoutError') problems.push(`a time limit between two calls: ${late}`)
    // also between calls that are asked for at once
    const signal = AbortSignal.timeout(200)
    let longest = 0
    let last = performance.now()
    const ticks = setInterval(() => { longest = Math.max(longest, performance.now() - last); last = performance.now() }, 5)
    const once = await Promise.allSettled(Array.from({ length: 400 }, () => lib.redact(files['long.pdf'], { texts: ['Nobody Atall'], signal, onWarning () {} })))
    clearInterval(ticks)
    if (!once.some((one) => one.reason?.name === 'TimeoutError')) problems.push(`a time limit for calls at once: ${once.filter((one) => one.status === 'fulfilled').length} of ${once.length} came to their end`)
    if (longest > 1000) problems.push(`nobody else had a turn for ${longest} ms`)
    // and within one file: its pages are read some at a time
    const pages = await (async () => {
      const pdf = await lib.open(files['long.pdf'], { signal: AbortSignal.timeout(300) })
      for (let i = 0; i < 100000; i++) for await (const page of pdf) await page.extractChars()
    })().then(() => null, (e) => e)
    if (pages?.name !== 'TimeoutError') problems.push(`a time limit between two pages: ${pages}`)
  }
  for (const [name, call] of Object.entries({ path: () => lib.open('a.pdf'), output: () => lib.fromHtml('<p>x', { output: 'a.pdf' }), file: () => lib.fromHtml({ file: 'a.html' }), invoice: () => lib.fromHtml('<p>x', { invoice: { file: 'a.xml' } }), attach: () => lib.fromHtml('<p>x', { attach: [{ file: 'a.csv' }] }),
    draft: () => lib.fromHtml('<p>x', { invoice: '<a/>', draftOutput: 'a.pdf' }), directory: () => lib.attachments(a, { directory: 'x' }) })) {
    const said = await call().then(() => null, (e) => e)
    if (said?.code !== 'usage' || !said.message.includes('there are no files here')) problems.push(`${name}: ${said?.message}`)
  }
  return problems
}
