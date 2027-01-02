// Runs every example of docs/node.md, compares what it prints, and checks its types.
//
//   PDFBLOOD_BINARY=./pdfblood node npm/tests/docs.mjs MODULES [--show]
//
// MODULES is a folder in which the packages of npm/tests/packages.json are installed. An example is a ts or tsx block; the text block after it
// is what it must print. A comment before it, `<!-- then: CODE -->`, goes on where the example ends, such as with a request to its
// server, and throws when something is wrong. An example that writes NAME.pdf and shows nothing has to give the words that WORDS has for it.
// `<!-- see: FILE -->` names the test that runs it. The files are those of the benchmark: python3 benchmark/files.py
import { execFile } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { promisify } from 'node:util'

const run = promisify(execFile)
const root = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..')
const files = path.join(root, '.cache', 'benchmark', 'files')
const [modules, show] = process.argv.slice(2)
if (!modules || !fs.existsSync(files)) throw new Error('name the folder with the packages, and run python3 benchmark/files.py first')

// the reasons of `look` in the types are those of the reference, which the program has: of `redact` and of `tag`
const reasons = (text, begin, end, quoted) => [...text.slice(text.indexOf(begin), text.indexOf(end, text.indexOf(begin))).matchAll(quoted)].map((one) => one[1])
const sorted = (list) => [...new Set(list)].sort().join()
const reference = fs.readFileSync(path.join(root, 'docs', 'reference.md'), 'utf8')
const rows = ['What a person has to look at', 'What `tag` asks or is not certain of', 'What does not agree in an invoice'].map((head) => {
  const table = reference.split(`| \`why\` | ${head} |\n|---|---|\n`)[1]
  return table.slice(0, table.indexOf('\n\n')).split('\n').map((row) => row.split('|')[1]).join()
}).join()
const types = fs.readFileSync(path.join(root, 'npm', 'lib', 'index.d.ts'), 'utf8')
const inTypes = [['export interface Look {', '/**', "why: '"], ['export type TagQuestion', '/**', '='], ['export type TagDoubt', '\n\n', '=']].flatMap(([from, to, begin]) => reasons(types.slice(types.indexOf(from)), begin, to, /'([a-z_]+)'/g))
if (sorted(inTypes) !== sorted(reasons(`${rows}END`, '', 'END', /`([a-z_]+)`/g))) throw new Error('`why` of `Look` in index.d.ts has other words than docs/reference.md')

const WORDS = {
  react: 'Invoice 17\nOak shelf', vue: 'Invoice 17\nOak shelf', svelte: 'Invoice 17\nOak shelf', echarts: 'Jan Feb Mar', vega: 'month', d3: '', chartjs: 'Sales'
}

const text = fs.readFileSync(path.join(root, 'docs', 'node.md'), 'utf8')
const examples = [...text.matchAll(/(?:<!-- (then|see):\s((?:(?!-->)[\s\S])*)-->\n)?^```(tsx?|jsx?|mjs)\n([\s\S]*?)^```\n(?:\n```text\n([\s\S]*?)^```$)?/gm)]
if (examples.length !== [...text.matchAll(/^```(tsx?|jsx?|mjs)$/gm)].length) throw new Error('an example is not understood')

// inside the folder with the packages, so that they are found; each has files of its own, for some write
const work = fs.mkdtempSync(path.join(path.resolve(modules), 'docs-'))
const wrong = []
try {
  const typed = []
  fs.writeFileSync(path.join(work, 'Invoice.svelte'), "<script>let { items } = $props()</script>\n<h1>Invoice 17</h1><ul>{#each items as item}<li>{item}</li>{/each}</ul>\n<style>h1 { color: navy }</style>\n")
  const { compile } = await import(path.join(path.resolve(modules), 'node_modules', 'svelte', 'src', 'compiler', 'index.js'))
  const svelte = compile(fs.readFileSync(path.join(work, 'Invoice.svelte'), 'utf8'), { generate: 'server', css: 'injected' }).js.code
  await Promise.all(examples.map(async ([, kind, note, language, code, shown], i) => {
    const number = i + 1
    if (kind === 'see') {
      if (!fs.existsSync(path.join(root, note.trim()))) wrong.push(`example ${number}: there is no ${note}`)
      return
    }
    const output = /output: '(\w+)\.pdf'/.exec(code)?.[1]
    if (shown === undefined && kind === undefined && !(output in WORDS)) return wrong.push(`example ${number} has no output`)
    const place = path.join(work, `example${number}`)
    fs.cpSync(files, place, { recursive: true })
    const name = `example.${language === 'tsx' ? 'tsx' : 'ts'}`
    fs.writeFileSync(path.join(place, name), code)
    fs.writeFileSync(path.join(place, 'Invoice.svelte.d.ts'), "import type { Component } from 'svelte'\ndeclare const it: Component<{ items: string[] }>\nexport default it\n")
    typed.push(path.join(place, name))
    fs.writeFileSync(path.join(place, 'svelte.js'), svelte)
    fs.writeFileSync(path.join(place, 'run.ts' + (language === 'tsx' ? 'x' : '')), code.replace('./Invoice.svelte', './svelte.js') + (kind === 'then' ? `\n${note}` : ''))
    const build = await import(path.join(path.resolve(modules), 'node_modules', 'esbuild', 'lib', 'main.js'))
    await build.default.build({ entryPoints: [path.join(place, 'run.ts' + (language === 'tsx' ? 'x' : ''))], outfile: path.join(place, 'run.mjs'), format: 'esm', jsx: 'automatic', logLevel: 'error' })
    let result
    try {
      result = await run(process.execPath, ['run.mjs'], { cwd: place, timeout: 50_000 })
      if (output in WORDS && shown === undefined) {
        const { open } = await import('../lib/index.mjs')
        const pdf = await open(path.join(place, `${output}.pdf`))
        const got = await pdf.pages[0].extractText()
        await pdf.close()
        if (!got.includes(WORDS[output])) wrong.push(`example ${number}: the PDF of ${output} says ${JSON.stringify(got)}`)
      }
    } catch (error) {
      result = { stdout: error.stdout ?? '', stderr: `${error.stderr ?? ''}${error.message}`, failed: true }
    }
    if (show) console.log(`--- ${number}\n${result.stdout}${result.stderr}`)
    // nothing may be missing from what the examples read
    if (result.failed || (shown !== undefined && result.stdout !== shown) || result.stderr.includes('PdfbloodWarning')) wrong.push(`example ${number} prints:\n${result.stdout}${result.stderr}`)
  }))
  fs.writeFileSync(path.join(work, 'tsconfig.json'), JSON.stringify({
    compilerOptions: { strict: true, noUncheckedIndexedAccess: true, exactOptionalPropertyTypes: true, noEmit: true, skipLibCheck: true, jsx: 'react-jsx', module: 'esnext', moduleResolution: 'bundler', target: 'es2023', lib: ['es2023', 'esnext.disposable', 'dom', 'dom.iterable'], types: ['node'], allowArbitraryExtensions: true },
    files: typed
  }))
  try {
    await run(process.execPath, [path.join(path.resolve(modules), 'node_modules', 'typescript', 'bin', 'tsc'), '-p', work])
  } catch (error) {
    wrong.push(`types:\n${error.stdout || error.message}`)
  }
} finally {
  fs.rmSync(work, { recursive: true, force: true })
}
if (wrong.length > 0) {
  console.log(`docs/node.md shows something else than its examples do:\n${wrong.join('\n')}`)
  process.exitCode = 1
} else console.log(`docs/node.md: ${examples.length} examples do what it says, and their types are right`)
