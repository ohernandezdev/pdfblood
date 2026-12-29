// Time and memory of the library beside what people use for the same in Node.js, on public files. Linux.
//
//   python3 benchmark/files.py
//   mkdir ../rivals && cd ../rivals && npm install --ignore-scripts unpdf@3.1.0 pdf-parse@2.4.5 pdf-lib@1.17.1 pdfsheaf@0.1.1 \
//     @pdfs/blood-pdf@0.2.13 puppeteer-core@26.3.0
//   scripts/wasm.sh
//   PDFBLOOD_BINARY=... CHROMIUM=/path/to/chrome node npm/tests/rivals.mjs ../rivals [TASK]
//
// text    the text of every page of the "speed" files of benchmark/files.txt, one file after another
// merge   those files into one
// form    three fields of medicare-forms.pdf
// html    the pages of tests/html, each to a PDF
//
// Each tool does a task in a process of its own that has done it once on a small input before, so that loading code is not counted. The
// time is the median of three rounds; `first` is that of a new process from its start to the first small result. Memory is the
// most that the process and those it started held at one time, looked at every few milliseconds, pages that they share counted once.
// For Chromium its start is given apart, and it stays open for all pages, which is the fastest way to use it.
import { spawn } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import process from 'node:process'
import { fileURLToPath, pathToFileURL } from 'node:url'

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..')
const files = path.join(root, '.cache', 'benchmark', 'files')
const [modules, task, tool] = process.argv.slice(2)
const load = (name) => {
  const about = JSON.parse(fs.readFileSync(path.join(modules, 'node_modules', name, 'package.json'), 'utf8'))
  const pick = (one) => typeof one === 'string' ? one : pick(one.node ?? one.import ?? one.default)
  return import(pathToFileURL(path.resolve(modules, 'node_modules', name, about.exports ? pick(about.exports['.'] ?? about.exports) : about.main)).href)
}
const ours = () => import('../lib/index.mjs')
const wasm = () => import('../wasm/node.mjs')
const bytes = (file) => new Uint8Array(fs.readFileSync(file))

const small = path.join(root, 'tests', 'cases', 'A3-invoice.pdf')
const speed = () => fs.readFileSync(path.join(root, 'benchmark', 'files.txt'), 'utf8').split('\n').filter((l) => l.split(' ')[1] === 'speed').map((l) => path.join(files, l.split(' ')[2]))
const pages = () => fs.readdirSync(path.join(root, 'tests', 'html')).filter((n) => n.endsWith('.html')).sort().map((n) => fs.readFileSync(path.join(root, 'tests', 'html', n), 'utf8'))
const form = path.join(files, 'medicare-forms.pdf')
const values = { 'City 1': 'Bergen', 'Street Address 1': 'Nygata 5', 'Zip Code 1': '5003' }

// each gives a function that does the task on an input, and says how much came out
const TOOLS = {
  text: {
    async pdfblood () {
      const { open } = await ours()
      return async (list) => {
        let length = 0
        for (const file of list) {
          const pdf = await open(file)
          for await (const page of pdf) length += (await page.extractText()).length
          await pdf.close()
        }
        return length
      }
    },
    async 'pdfblood, all at once' () {
      const { open } = await ours()
      return async (list) => {
        const lengths = await Promise.all(list.map(async (file) => {
          const pdf = await open(file)
          let length = 0
          for await (const page of pdf) length += (await page.extractText()).length
          await pdf.close()
          return length
        }))
        return lengths.reduce((a, b) => a + b)
      }
    },
    async 'pdfblood/wasm' () {
      const { open } = await wasm()
      return async (list) => {
        let length = 0
        for (const file of list) {
          const pdf = await open(bytes(file))
          for await (const page of pdf) length += (await page.extractText()).length
          await pdf.close()
        }
        return length
      }
    },
    async unpdf () {
      const { extractText, getDocumentProxy } = await load('unpdf')
      return async (list) => {
        let length = 0
        for (const file of list) length += (await extractText(await getDocumentProxy(bytes(file)), { mergePages: true })).text.length
        return length
      }
    },
    async 'pdf-parse' () {
      const { PDFParse } = await load('pdf-parse')
      return async (list) => {
        let length = 0
        for (const file of list) {
          const parser = new PDFParse({ data: bytes(file) })
          length += (await parser.getText()).text.length
          await parser.destroy()
        }
        return length
      }
    },
    async pdfsheaf () {
      const { PDF } = await load('pdfsheaf')
      return async (list) => {
        let length = 0
        for (const file of list) length += (await PDF.open(bytes(file))).text().length
        return length
      }
    }
  },
  merge: {
    async pdfblood () {
      const { merge } = await ours()
      return async (list) => (await merge(list, { onWarning () {} })).length
    },
    async 'pdfblood/wasm' () {
      const { merge } = await wasm()
      return async (list) => (await merge(list.map(bytes), { onWarning () {} })).length
    },
    async 'pdf-lib' () {
      const { PDFDocument } = await load('pdf-lib')
      return async (list) => {
        const all = await PDFDocument.create()
        for (const file of list) {
          const pdf = await PDFDocument.load(bytes(file), { ignoreEncryption: true })
          for (const page of await all.copyPages(pdf, pdf.getPageIndices())) all.addPage(page)
        }
        return (await all.save()).length
      }
    },
    async pdfsheaf () {
      const { PDF } = await load('pdfsheaf')
      return async ([first, ...rest]) => {
        const all = await PDF.open(bytes(first))
        for (const file of rest) all.append(bytes(file))
        return all.save().length
      }
    }
  },
  form: {
    async pdfblood () {
      const { fillForm } = await ours()
      return async () => (await fillForm(form, values, { onWarning () {} })).length
    },
    async 'pdfblood/wasm' () {
      const { fillForm } = await wasm()
      return async () => (await fillForm(bytes(form), values, { onWarning () {} })).length
    },
    async 'pdf-lib' () {
      const { PDFDocument } = await load('pdf-lib')
      return async () => {
        const pdf = await PDFDocument.load(bytes(form))
        for (const [name, value] of Object.entries(values)) pdf.getForm().getTextField(name).setText(value)
        return (await pdf.save()).length
      }
    },
    async pdfsheaf () {
      const { PDF } = await load('pdfsheaf')
      return async () => {
        const pdf = await PDF.open(bytes(form))
        pdf.fill(values)
        return pdf.save().length
      }
    }
  },
  html: {
    async pdfblood () {
      const { fromHtml } = await ours()
      return async (list) => {
        let length = 0
        for (const html of list) length += (await fromHtml(html, { onWarning () {} })).length
        return length
      }
    },
    async 'pdfblood/wasm' () {
      const { fromHtml } = await wasm()
      return async (list) => {
        let length = 0
        for (const html of list) length += (await fromHtml(html, { onWarning () {} })).length
        return length
      }
    },
    async 'blood-pdf' () {
      const { pdf } = await load('@pdfs/blood-pdf')
      return async (list) => {
        let length = 0
        for (const html of list) length += (await pdf(html, { format: 'A4', margin: { top: '1cm', right: '1cm', bottom: '1cm', left: '1cm' }, tagged: false, onWarning () {} })).length
        return length
      }
    },
    async puppeteer () {
      const { default: puppeteer } = await load('puppeteer-core')
      const start = performance.now()
      const browser = await puppeteer.launch({ executablePath: process.env.CHROMIUM, headless: 'shell', args: ['--no-sandbox'] })
      const page = await browser.newPage()
      const work = async (list) => {
        let length = 0
        for (const html of list) {
          await page.setContent(html)
          length += (await page.pdf({ format: 'A4', preferCSSPageSize: true, printBackground: true, tagged: false, margin: { top: '1cm', right: '1cm', bottom: '1cm', left: '1cm' } })).length
        }
        return length
      }
      work.started = performance.now() - start
      work.end = () => browser.close()
      return work
    }
  }
}

if (tool !== undefined) {
  const work = await TOOLS[task][tool]()
  const little = task === 'html' ? ['<h1>Invoice 17</h1>'] : [small]
  await work(little)
  console.log(JSON.stringify({ first: performance.now() }))
  const all = task === 'html' ? pages() : task === 'form' ? [] : speed()
  const times = []
  let length = 0
  for (let i = 0; i < 3; i++) {
    const start = performance.now()
    length = await work(all)
    times.push(performance.now() - start)
  }
  console.log(JSON.stringify({ time: times.sort((a, b) => a - b)[1], length, started: work.started }))
  await work.end?.()
  process.exit(0)
}

/** Kilobytes that a process and all below it hold. */
function held (pid) {
  try {
    const own = /^Pss:\s+(\d+)/m.exec(fs.readFileSync(`/proc/${pid}/smaps_rollup`, 'utf8'))
    const below = fs.readdirSync(`/proc/${pid}/task`).flatMap((thread) => fs.readFileSync(`/proc/${pid}/task/${thread}/children`, 'utf8').split(' ').filter(Boolean))
    return Number(own?.[1] ?? 0) + below.reduce((sum, child) => sum + held(child), 0)
  } catch {
    return 0
  }
}

for (const one of task === undefined ? Object.keys(TOOLS) : [task]) {
  for (const name of Object.keys(TOOLS[one])) {
    if (name === 'puppeteer' && !process.env.CHROMIUM) {
      console.log(`${one} ${name}: CHROMIUM does not name a browser`)
      continue
    }
    const child = spawn(process.execPath, [fileURLToPath(import.meta.url), modules, one, name], { stdio: ['ignore', 'pipe', 'pipe'] })
    let out = ''
    let errors = ''
    child.stdout.on('data', (part) => { out += part })
    child.stderr.on('data', (part) => { errors += part })
    let most = 0
    const timer = setInterval(() => { most = Math.max(most, held(child.pid)) }, 5)
    await new Promise((resolve) => child.on('close', resolve))
    clearInterval(timer)
    const [first, rest] = out.trim().split('\n').map((line) => { try { return JSON.parse(line) } catch { return undefined } })
    if (!rest) console.log(`${one.padEnd(6)}${name.padEnd(22)} fails: ${errors.split('\n').find((l) => /Error/.test(l))?.slice(0, 200)}`)
    else console.log(`${one.padEnd(6)}${name.padEnd(22)} ${rest.time.toFixed(0).padStart(6)} ms, ${(most / 1024).toFixed(0).padStart(5)} MB, first ${first.first.toFixed(0).padStart(4)} ms${rest.started ? `, of them ${rest.started.toFixed(0)} ms to start the browser` : ''}; ${rest.length} out`)
  }
}
